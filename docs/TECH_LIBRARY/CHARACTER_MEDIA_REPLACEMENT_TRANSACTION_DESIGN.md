# Character Media Replacement Transaction Design

Status: design only; not wired to the application or production.

## 1. Purpose and safety invariant

Replace one character reference image without creating a period in which the character loses its last known-good image.

The governing invariant is:

> The currently referenced asset remains readable until a different asset has been uploaded, independently verified as `ready`, and atomically made current. The previous asset is eligible for cleanup only after the pointer/manifest switch commits.

A failed upload, verification, authorization check, optimistic-version check, or transaction must leave the old reference intact. No browser code may delete Storage objects or call service-role cleanup RPCs.

## 2. Identity model

- A cloud media asset is immutable after reservation: its bytes, SHA-256, size, MIME type, owner, character, and local reference identity are bound.
- A changed image MUST receive a new local reference identity. Reusing the old `local_reference_id` with different bytes is rejected by the existing identity binding and must remain rejected.
- The replacement request identifies the old current asset and the new ready asset explicitly. It must not infer identity from a filename or array position.
- Both assets must belong to the authenticated owner and the same character. The new asset must be `ready`; the old asset must still be the expected current asset.

## 3. Required lifecycle

### Phase A — stage new media

1. Authenticate the caller and resolve the owned character server-side.
2. Reserve/upload the changed image under a NEW local reference ID and idempotency key.
3. Verify the stored object through the existing media verification pipeline.
4. Wait until the media catalog reports `ready`; compare asset ID, character ID, local reference ID, SHA-256, byte size, and MIME type.
5. Do not mutate the active character manifest or request cleanup for the old asset during this phase.

If any step fails, retain the old current asset. A newly uploaded but unreferenced asset may remain for later reconciliation; do not eagerly delete it.

### Phase B — atomic switch

Provide a server-only authenticated replacement operation backed by one database transaction/RPC. Its input should include:

- authenticated owner (derived from the session, never trusted from request JSON);
- character ID;
- expected character/manifest version;
- stable reference slot/key being replaced;
- expected old asset ID;
- new asset ID and new local reference ID;
- expected new asset fingerprint (SHA-256, size, MIME);
- a stable replacement operation/idempotency ID so a lost-response retry returns the committed result and cannot create a second cleanup event.

Within the transaction, in a consistent lock order:

1. Lock the owned character row and validate that cleanup has not been requested.
2. Validate the expected version and that the slot still points to the expected old asset. A stale version or changed pointer returns a conflict without changing either asset.
3. Lock both media rows in deterministic asset-ID order.
4. Validate same owner and character, old asset is the current referenced asset and is in an allowed live state, new asset is `ready`, and its immutable fingerprint matches the request.
5. Update the manifest/reference slot to the new asset and increment the character version exactly once.
6. Only after the reference no longer points to the old asset, mark the old asset `cleanup_pending` and insert exactly one replacement-scoped outbox event in the SAME transaction.
7. Commit. The cleanup worker later claims and deletes the old Storage object, then finalizes metadata. The browser never performs Storage deletion.

The implementation must be a NEW replacement-specific server-only RPC/transaction. The existing `pwa_update_character_versioned` updates the character manifest/version but does not also tombstone a media asset and enqueue cleanup; calling it separately from cleanup would create an unsafe split transaction. The existing `pwa_request_character_media_cleanup` is a WHOLE-CHARACTER deletion workflow, not a single-reference cleanup API, and must not be repurposed for replacement. The new RPC must update the manifest, old asset status, and outbox row atomically while following the established character-version and media cleanup locking conventions. Do not introduce a second, weaker reference representation or bypass the existing reference guard.


## 4A. Replacement cleanup is a distinct worker scope

The existing cleanup outbox is NOT directly reusable for a single-reference replacement:

- The current `media_cleanup_requested` claim path requires the character's `cleanup_operation_id` to equal the outbox operation ID. That flag represents whole-character deletion.
- The existing completion path also requires that same whole-character cleanup intent.
- The existing `pwa_request_character_media_cleanup` RPC tombstones the complete character asset set and sets the character deletion intent. It must never be called for replacing one image.

Therefore a replacement must use a distinct event type, for example `media_reference_replacement_cleanup_requested`, and a distinct operation scope. The feature migration must extend the outbox event-type constraint and update the cleanup worker's claim/completion logic (or add narrowly scoped replacement claim/completion RPCs) so that:

1. The event is eligible only when its asset is `cleanup_pending`, belongs to the owner and character, and its replacement operation is recorded.
2. The character itself is still present and is NOT required to have `cleanup_operation_id` set.
3. Before returning a Storage key, the claim transaction rechecks that no character passport, other media metadata, or other media row references the exact old object key. A surviving reference must fail closed and go to an auditable non-deleting state.
4. Completion is fenced by event ID, owner, asset ID, operation ID, and claim token; it may mark the old asset `deleted` and detach it only after the worker confirms DELETE/404.
5. Whole-character deletion events retain their existing stricter `cleanup_operation_id` checks and behavior. The two scopes must not be conflated.

The pure outbox model and cleanup repository/worker allowlists must also recognize the new event type. Until this is implemented and race-tested, the replacement transaction must NOT enqueue the existing whole-character cleanup event and must NOT attempt to delete the old object.

## 4. Failure and retry semantics

- Upload retry with identical bytes and identity: same idempotency key, same reservation/asset.
- Changed bytes: new local reference identity and new idempotency key.
- Upload/verification failure: old pointer unchanged.
- New asset not `ready`: switch rejected.
- Expected version or old pointer mismatch: conflict (409); old pointer and old asset unchanged. Keep the new ready asset for explicit reconciliation; do not automatically delete it.
- Transaction rollback: manifest, old asset state, and outbox remain unchanged.
- Lost response after successful commit: retry must be idempotent. The operation should persist or derive a replacement operation identity so a retry can return the already-committed result rather than switching twice.
- Cleanup retry/dead-letter: new asset remains current and readable; old asset remains tombstoned/cleanup-pending and is never reattached automatically.
- Account switch during a client workflow: stop subsequent client steps using the existing owner/context-version fence. Server authorization remains authoritative.

## 5. Concurrency requirements

Add disposable-PostgreSQL two-session tests for:

1. Two replacements racing from the same expected version: exactly one commits; the other conflicts.
2. Replacement racing character cleanup: either cleanup intent wins and replacement is rejected, or replacement commits first and cleanup observes the new manifest; no dangling current pointer.
3. Replacement racing a second manifest edit: optimistic versioning prevents lost updates.
4. Replacement racing old-asset cleanup: cleanup must not claim/delete an asset that is still referenced; after atomic switch it may be claimed.
5. Two identical retries: one logical replacement and one cleanup outbox event.
6. New asset becoming non-ready or fingerprint mismatch before transaction: reject with no pointer change.
7. Cross-owner and cross-character asset substitution: reject before manifest mutation.
8. Transaction failure between manifest update and outbox insertion: rollback both changes.
9. Lost-response retry after commit: return the committed result without duplicate outbox events.
10. Cleanup worker failure/dead-letter after switch: new pointer remains healthy and old tombstone remains auditable.
11. Replacement RPC must reject any new asset still in `object_uploaded`, even when its object exists in Storage; only the verification worker may transition it to `ready`.
12. Replacement cleanup claim/completion must be isolated from whole-character deletion intent; the existing worker's `media_cleanup_requested` contract cannot process a replacement-scoped event as-is.

All race tests must run only against disposable CI PostgreSQL, never the live Supabase project.

## 6. API and authorization boundary

The future API route should:
- require a valid authenticated bearer token;
- derive owner identity from the verified session;
- validate UUIDs and request shape;
- reject foreign characters/assets without revealing their existence;
- call one narrow server-side transaction operation;
- return the committed character version and replacement status;
- use private/no-store response headers;
- never expose service-role credentials or signed Storage deletion authority to the browser.

No user-facing DELETE route should be introduced as a shortcut for replacement. No client-side Storage DELETE and no direct browser RPC to cleanup functions.

## 7. Rollout gates

Do not connect this design to UI until all gates pass:

- migration/RPC reviewed for grants, RLS interaction, immutable identity constraints, deterministic lock ordering, and rollback behavior;
- backend route tests cover auth, ownership, validation, conflicts, idempotency, and no Storage deletion;
- disposable PostgreSQL transaction and concurrency tests pass;
- cleanup outbox integration proves old media is queued only after the pointer switch;
- frontend adapter tests prove account/context fencing and stale-version handling;
- explicit read-only review confirms no production schema, secrets, Render service, or live Supabase changes.

A separate approval is required before any production migration, deployment, or live-data operation.

## 8. Current implementation boundary

The repository currently has immutable media upload identity, upload verification, a local backup coordinator, a pure replacement planning service, and cleanup outbox infrastructure. The pure planner now requires the new asset to already be `ready`; it does not perform the state transition. The existing versioned character RPC and whole-character cleanup RPC cannot safely be composed to replace one image. These pieces do NOT yet constitute an end-to-end cloud replacement feature. The user-facing atomic replacement route/RPC and UI integration remain future work.

This document records the required contract only. It does not claim that replacement is implemented.


## 9. Verified manifest-to-asset mapping and identity gap

A read-only inspection of the current frontend, upload API, and identity migration confirmed an important gap that must be resolved before implementing the replacement RPC:

- The character passport currently stores `reference_data.referenceImages[]` entries with `id`, `name`, and `type`. The frontend's backup serializer copies those three fields; it does not store a cloud `asset_id`.
- The upload API accepts `local_reference_id` and returns an explicit mapping containing `asset.id`, `asset.character_id`, and `asset.local_reference_id`.
- Migration `0025_character_reference_identity_binding.sql` binds `media_assets.local_reference_id` to one immutable asset per owner/character. Reusing that identity for changed bytes is intentionally rejected.
- The current UI generates a new composite reference ID for every newly selected file and uses that same value as the local IndexedDB image key and the manifest entry's `id`.
- The owner-scoped media catalog can therefore resolve a manifest entry to its cloud asset by matching the entry's current `id` to `media_assets.local_reference_id`; it must not guess from array position, filename, or a client-supplied asset ID.

This means the current `id` conflates two concepts: the logical reference slot shown in the character passport, and the immutable identity of the uploaded bytes. A changed image needs a new `local_reference_id`, but a replacement should preserve the logical slot. The current manifest has no separate field for those concepts.

### Required additive manifest v2 contract

Before the atomic replacement RPC is implemented, introduce a backward-compatible manifest representation with two distinct identifiers:

```json
{
  "slot_id": "stable-logical-reference-id",
  "asset_local_reference_id": "immutable-upload-identity",
  "name": "Reference name",
  "type": "image/jpeg"
}
```

Rules:

1. `slot_id` identifies the logical reference in the character passport and remains stable when its image changes.
2. `asset_local_reference_id` identifies the immutable upload and must match exactly one `media_assets.local_reference_id` for the same owner and character.
3. For a legacy entry containing only `id`, interpret that value as both the initial `slot_id` and the current `asset_local_reference_id`. Do not rewrite legacy rows as a side effect of reading them.
4. A replacement keeps `slot_id`, assigns a fresh `asset_local_reference_id`, and changes only that slot's asset binding and permitted display metadata.
5. The catalog response remains the authoritative source of cloud `asset_id`, lifecycle state, and verified fingerprint. The manifest must not become a second source of truth for those fields.
6. Reject duplicate slot IDs, duplicate asset-local-reference bindings within one passport, missing catalog matches, ambiguous matches, cross-character matches, and a new identity already bound to another asset.
7. The initial migration path must be additive and preserve old clients' ability to read legacy `id` entries. Any write that upgrades an entry must be version-checked and tested for round-trip compatibility.

### Replacement RPC identity contract

The future RPC should identify the target by `slot_id`, the expected old `asset_local_reference_id`, and the new `asset_local_reference_id`. It should resolve and lock the old/new `media_assets` rows server-side using the authenticated owner and character. The RPC must independently verify:

- exactly one target slot exists and still points to the expected old local-reference identity;
- exactly one old asset and one new asset match their respective local-reference identities for that owner and character;
- the old asset is still live and is not already tombstoned;
- the new asset is `ready` and its stored fingerprint is the one verified by the upload verifier;
- no other passport slot or metadata reference still points to the old object before scheduling its deletion.

The client must not choose a raw Storage path or supply authority to delete an object. The RPC returns a conflict if the slot binding or character version changed. The old pointer and old object remain intact on every rejected or rolled-back attempt.

## 10. Implementation boundary after the manifest compatibility audit

The manifest v2 serializer compatibility layer is now present and browser-tested, as recorded in section 12. It supports legacy and v2 entry shapes, merge preservation, and malformed/duplicate identity rejection.

This does NOT yet prove that the runtime media catalog resolver is complete or that a cloud replacement operation exists. Before implementing the atomic replacement RPC, verify the catalog-to-manifest mapping at the actual API boundary and test that it resolves by owner + character + exact `local_reference_id`, never by filename, array order, or client-supplied asset UUID. The next server-side milestone is the transaction and its disposable PostgreSQL tests; cleanup worker support remains a separate milestone.

## 11. Additional audit: prevent duplicate deletion across cleanup scopes

A further read-only audit of migration 0019 found a cross-scope race that must be closed before implementing the replacement worker:

- The whole-character request RPC accepts an asset already in `cleanup_pending` and can enqueue a new `media_cleanup_requested` event for it.
- A replacement operation uses a different event type, `media_reference_replacement_cleanup_requested`.
- The existing uniqueness constraint is scoped to `(asset_id, operation_id, event_type)`; it does not prevent two active events of different cleanup scopes from targeting the same immutable Storage object.
- Therefore, simply adding a replacement event type and separate RPCs could allow two workers to receive the same object key and issue overlapping Storage DELETE requests if whole-character deletion starts after a replacement switch.

Required guard for the feature migration:

1. Add a partial unique index allowing at most one active deletion event per asset across both cleanup event types. The active states are `pending` and `claimed`; terminal `delivered` and `dead_letter` events remain auditable.
2. A conflicting whole-character cleanup reservation must fail atomically and leave its character deletion marker unset. The caller can retry after the replacement event reaches a terminal state. Do not catch and suppress this uniqueness conflict.
3. A replacement transaction must likewise fail closed if a whole-character cleanup event is already active; the existing character cleanup marker and character-row lock are additional fences.
4. Replacement claim, completion, and retry RPCs must use a consistent character -> outbox event -> media asset lock order. The claim must recheck exact object-key references under the same advisory lock convention as migration 0019 before returning a Storage key.
5. The replacement claim must carry and fence the replacement operation ID as well as event, owner, asset, and claim token. The completion RPC may detach the old asset only after the external worker confirms DELETE/404.
6. Add disposable-PostgreSQL tests for both orderings: replacement reservation first, then whole-character cleanup; and whole-character cleanup first, then attempted replacement. Also race two claimers and verify that only one active event can ever authorize deletion for an asset.

This is a required safety invariant, not an optimization. It is deliberately stricter than allowing both event types to coexist and hoping one worker wins. The migration and any worker support remain feature-branch-only until the race matrix passes; no production database or worker is to be activated by this work.


## 12. Follow-up implementation audit and verified cross-scope fence

The manifest v2 compatibility work described above is now present on the feature branch:

- `character-cloud-restore.js` parses legacy `{id,name,type}` and v2 `{slot_id,asset_local_reference_id,name,type}` entries.
- Its serializer preserves legacy form when slot and immutable upload identity are the same, preserves v2 identity when merging legacy local cards with cloud data, and rejects malformed or duplicate identities.
- `app.js` uses this serializer for cloud backup writes.
- Browser tests cover legacy round-trip, v2 round-trip, cloud/local merge, explicit identity update, duplicate rejection, and malformed explicit identities.
- This is serializer compatibility only. The UI still does not offer an end-to-end cloud replacement operation, and no atomic server-side switch exists.

### Cross-scope deletion fence verification

Migration `0026_media_cleanup_cross_scope_fence.sql` now:

1. Adds `media_reference_replacement_cleanup_requested` to the outbox event-type constraint.
2. Refuses to install if duplicate active deletion events already exist for an asset.
3. Adds the partial unique index `media_asset_outbox_one_active_cleanup_per_asset` across both deletion event types and active states `pending` / `claimed`.
4. Leaves the existing whole-character claim, completion, and retry RPCs unchanged. They still process only `media_cleanup_requested`.

Disposable CI coverage now includes both sequential orderings and a two-session PostgreSQL race harness. At commit `c661304614f6d9299a626825e0bb75964fcf3b7a`, both the push run `46180809888` and PR run `46180814888` completed successfully. The PR run also passed the cross-scope race step. This proves the reservation uniqueness fence under the tested orderings; it does not prove replacement-worker claiming or two-claimer behavior, which do not exist yet.

### Next implementation boundary: replacement transaction, still inactive

The next migration should add a new narrowly scoped RPC, not alter the existing whole-character functions. Proposed signature:

```sql
pwa_replace_character_reference_v1(
  p_owner_id uuid,
  p_character_id uuid,
  p_expected_character_version bigint,
  p_slot_id text,
  p_expected_old_local_reference_id text,
  p_new_local_reference_id text,
  p_replacement_operation_id uuid,
  p_expected_new_sha256 text,
  p_expected_new_size_bytes bigint,
  p_expected_new_file_type text
)
```

The backend must derive `p_owner_id` from the verified bearer identity; the browser must not call this RPC directly. The function must:

1. Validate every identifier and fingerprint; reject nulls, malformed IDs, unsupported MIME, invalid digest, and invalid size.
2. Lock the owned character row `FOR UPDATE`; reject if `cleanup_operation_id` is set; compare the exact expected version.
3. Check an operation receipt/idempotency record before treating a retry as a new switch. The receipt must bind owner, character, operation ID, slot, old/new identities, expected version, and resulting version. A reused operation ID with different inputs is a hard conflict.
4. Parse the existing `reference_data.referenceImages` array without rewriting unrelated keys. Resolve legacy `id` entries as slot and asset identity equal; resolve v2 entries by `slot_id` and `asset_local_reference_id`. Require exactly one target slot and exact old identity.
5. Resolve old and new `media_assets` rows by owner + character + `local_reference_id`, then lock the rows in deterministic asset-ID order. Never accept a client-supplied asset UUID, bucket, or Storage path as authority.
6. Require the new row to be `ready` and match the verifier-persisted SHA-256, size, and MIME. Require the old row to be live, attached to this character, and not already tombstoned.
7. Acquire the existing exact-object advisory lock for the old bucket/path and recheck that no other media row, media metadata, passport slot, or avatar still references that object. The target slot's old binding is the only reference expected to disappear.
8. Write a v2 slot entry retaining `slot_id` and setting the new `asset_local_reference_id`; increment character version once. In the same transaction, set the old asset to `cleanup_pending` and insert exactly one replacement-scoped outbox event. The partial unique index must reject an active whole-character cleanup event.
9. Store and return the operation receipt. Any failure rolls back the passport update, version bump, tombstone, receipt, and outbox insertion together.

The replacement cleanup claim/completion/retry functions must be added separately after this transaction is proven. They must use a consistent character -> outbox event -> media asset lock order, recheck references under the existing advisory lock before returning a Storage key, and fence event ID + owner + asset ID + replacement operation ID + claim token + lease. They must never require or set the whole-character `cleanup_operation_id`. Completion may detach the old asset only after the worker confirms Storage DELETE or 404. No existing worker is to be assumed compatible with the new event type.

### Required disposable test matrix before any route/UI wiring

- Legacy and v2 target-slot replacement, preserving unrelated manifest keys and slots.
- Stale character version and stale old-identity conflicts with byte-for-byte unchanged old manifest.
- New asset not ready; fingerprint mismatch; upload in progress; upload failed.
- Foreign owner, foreign character, ambiguous old/new local-reference identity, duplicate slot, missing catalog mapping.
- Same replacement operation retried with identical input returns the same committed result and one outbox event; reused operation ID with changed input conflicts.
- Two replacements from the same expected version: exactly one commits.
- Replacement versus whole-character cleanup in both lock acquisition orders.
- Replacement versus unrelated versioned manifest update.
- Transaction rollback after manifest update but before outbox insert.
- Replacement claim versus two concurrent claimers; only one valid lease and no duplicate deletion authorization.
- Stale/expired claim cannot complete or retry; worker DELETE/404 completion is idempotently fenced.
- Worker failure/dead-letter leaves the new pointer intact and old tombstone auditable.

Until these tests and route-level ownership/idempotency tests pass, do not add a user-facing replacement button, do not activate a worker for this event type, and do not execute the migration on live Supabase.


## 13. Follow-up audit: cleanup claim locking and worker scope

A read-only inspection of migration `0019_private_media_cleanup_outbox.sql`, `media_cleanup_repository.py`, and `media_cleanup_worker.py` identified additional implementation constraints. These findings are not proof that a replacement worker exists.

### Existing whole-character claim behavior

- `pwa_claim_media_cleanup` selects and locks an outbox event with `FOR UPDATE SKIP LOCKED`, then locks the media asset. It accepts only `media_cleanup_requested` and requires the owning character's `cleanup_operation_id` to match the event operation.
- The claim performs reference checks against other media rows, other media metadata, and other characters' passport/avatar fields. The current whole-character claim intentionally excludes the deleting character's own passport because the whole character is being removed.
- The current claim body does not acquire the exact-object advisory transaction lock used by the cleanup-reference triggers before its final reference checks and before returning the Storage key. A replacement claim must not copy this omission: it must serialize its final exact-key reference check with passport/metadata writes using the same key derivation convention, `hashtextextended(owner_id || ':' || bucket || ':' || storage_path, 0)`.
- The current claim locks outbox then media asset and does not lock the character row. That is a scope-specific existing behavior, not a safe template for a replacement claim that must coordinate with character edits and deletion. Do not change the existing whole-character RPC as part of this work.

### Required replacement claim lock protocol

The replacement claim must avoid holding an outbox lock while waiting for a character lock, because the replacement transaction and whole-character cleanup both serialize first on the character row. A safe implementation pattern to validate in disposable PostgreSQL is:

1. Read a candidate replacement event and its asset/character identifiers without taking a row lock; this is discovery only and grants no deletion authority.
2. Lock the owner-matched character row `FOR UPDATE`.
3. Lock and re-read the exact candidate outbox event; revalidate event type, status, operation ID, lease, owner, and asset association. If another claimant changed it while this claimant waited, return no claim and retry discovery.
4. Lock the exact media asset row and revalidate `cleanup_pending`, owner, character, bucket, and canonical path.
5. Acquire the exact-object advisory transaction lock, then recheck all relevant references, including the same character's passport with only the specific replaced slot excluded. Also check other passport/avatar references, other media rows, and media metadata.
6. Only after every check succeeds, issue the claim token and lease and return the server-stored Storage key.

Two claimers may discover the same candidate, but the character/event locks and post-lock revalidation must allow only one live lease. Tests must cover two claimers, expired leases, and a second claimant arriving while the first holds the character lock.

### Replacement worker allowlist gap

The existing Python cleanup repository's `_ALLOWED_RPC_FUNCTIONS` contains only the whole-character request/claim/complete/retry/finalize RPCs. Its claim result validator requires `character_id` but does not carry a replacement-specific operation fence. The existing worker validates a full character object key and calls only the whole-character cleanup repository functions. It must not be made to process replacement events merely by broadening the SQL event-type filter.

A replacement worker path must use separate repository functions and strict response schemas carrying at least event ID, owner ID, asset ID, character ID, replacement operation ID, claim token, bucket, storage path, attempts, and lease evidence. Completion and retry must include the replacement operation ID and must reject stale or expired claims. The worker may delete only after a valid replacement claim has passed the server-side exact-reference recheck; completion may detach the old asset only after Storage confirms DELETE or 404.

### Consequence for implementation order

The atomic replacement RPC and its idempotency receipt remain the first transaction milestone. Replacement claim/completion/retry and a separate worker implementation are a later milestone, after the transaction tests pass. The existing whole-character cleanup RPCs, repository allowlist, and worker must remain unchanged. No worker service is currently assumed to be running, and no replacement event may be activated or sent to Storage by the existing worker.


## 14. Schema and trigger contract verified before transaction implementation

A further read-only inspection of migrations 0012, 0018, 0019, 0023, and 0025 confirmed the following concrete database contracts. This section records existing behavior; it does not add or activate replacement functionality.

### Existing row and version contract

- `characters.version` is a positive `bigint`, initialized to 1. The existing `pwa_update_character_versioned` locks the owned character `FOR UPDATE`, rejects a non-null `cleanup_operation_id`, compares the expected version, then increments once. It has no operation-receipt/idempotency parameter.
- `media_assets` stores the authoritative `owner_id`, `character_id`, `bucket`, `storage_path`, `status`, `version`, `operation_id`, `size_bytes`, `content_sha256`, `file_type`, and `local_reference_id`. The owner/character composite FK prevents cross-owner attachment; migration 0025 makes the owner + character + local-reference identity unique.
- The upload reservation starts at `pending_upload`; upload completion may move it to `object_uploaded`; only the independent verification completion RPC moves it to `ready`, and that transition compares the verifier-returned SHA-256, size, MIME, width, and height with the reserved values. Failed/exhausted verification moves the asset to `upload_failed`. The replacement RPC must not promote an asset itself or accept `object_uploaded` as ready.
- `media_asset_outbox` already has claim token, lease expiry, attempt counters, event type, operation ID, and owner-scoped idempotency key. Migration 0026 adds the cross-scope active-event unique index; it does not implement replacement RPCs.

### Existing trigger and advisory-lock contract

- `pwa_guard_character_cleanup_reference` runs before insert/update of a character's `reference_data`, `avatar_url`, or owner. It gathers object keys present in the NEW passport/avatar, sorts by bucket and path, and takes transaction advisory locks derived from `hashtextextended(owner_id || ':' || bucket || ':' || storage_path, 0)`. It rejects a new pointer to an asset already in `cleanup_pending` or `deleted`.
- `pwa_guard_media_cleanup_reference` runs before insert/update of media owner, bucket, path, status, or metadata. It gathers the row's own key plus referenced keys in metadata, sorts them, takes the same advisory locks, and rejects metadata references to another asset already `cleanup_pending` or `deleted`.
- The media trigger does not replace the replacement RPC's full passport-reference audit. In particular, the replacement transaction must prove that the exact old object is no longer referenced by any other passport slot, avatar, media row, or metadata before it becomes eligible for deletion.
- The existing whole-character request locks the character first, sets its cleanup marker, then locks its complete child media set in bucket/path/ID order and takes exact-object advisory locks before tombstoning. Its claim path is a separate, older lock sequence and remains untouched.
- The upload-verification completion path documents a character-to-media lock-order requirement: it obtains a character `FOR KEY SHARE` before locking/updating outbox and media rows, to avoid conflict with whole-character cleanup's character-first locking.

### Lock-order issue to resolve in the RPC implementation

The character reference trigger acquires locks for every object key remaining in the NEW passport. A replacement transaction also needs the old object's advisory lock before its final reference check and tombstone. Taking the old-key lock first and then allowing the trigger to acquire the remaining NEW-manifest keys can create a lock-order inversion if another passport update holds one of those keys while waiting on the old key.

Therefore the implementation must not simply bolt an old-key lock onto the current versioned update. Before writing the manifest, the replacement RPC must derive the complete set of object keys relevant to the old and resulting passport state, acquire their advisory locks in one deterministic global order (bucket, then storage path, using the existing hash derivation), and then perform the exact-reference recheck and manifest/tombstone/outbox changes. The trigger's repeated acquisition of already-held transaction locks is safe within the same transaction. This ordering must be exercised by a two-session disposable PostgreSQL test with overlapping passport keys, in addition to the existing replacement/cleanup races.

The current schema review is not yet sufficient to safely write migration 0027: the replacement receipt table constraints, complete old-reference extraction rules for legacy and v2 manifests, and trigger-compatible lock acquisition need to be implemented and tested together. No SQL migration, backend route, worker, or UI change is made by this audit entry.

## 15. Upload/attachment ordering audit: staged assets must not look attached

A follow-up read-only audit of the actual backup handler, upload route, media catalog, and restore planner found that neither simple two-request ordering is safe with the current schema:

- The new-character backup path currently creates the cloud passport with its referenceImages manifest before any reference upload exists. A failed or absent upload therefore leaves a passport slot with no catalog asset.
- For an existing character, uploading first is not sufficient either. The upload reservation is already associated with the character and creates a catalog-visible media row; the catalog currently returns rows across lifecycle states, while restore treats any unmapped catalog asset as an integrity error. If the subsequent passport PATCH fails, the newly uploaded asset is an extra catalog object and can block restore.
- The existing additive-only manifest guard preserved old mappings but still allowed additions. That was not a sufficient safety boundary: an added manifest entry could be written before its corresponding verified asset had been attached.

### Required staged-attachment model

Before any upload coordinator is wired into the backup button, the server contract must distinguish an uploaded/staged object from an asset that is attached to a passport slot.

1. Reserve and upload a new immutable asset under the authenticated owner and character, then let the independent verifier alone move it to ready.
2. A staged asset must not be treated as an attached passport reference by the canonical restore catalog. The catalog must expose a separate, explicit staged/reconciliation view (or equivalent state) so abandoned uploads remain auditable without being mistaken for manifest attachments.
3. Add a narrow server-only attach operation. In one database transaction it must lock the owned character and asset, compare expected character version, verify exact owner/character/local-reference identity and verifier fingerprint, confirm the target slot policy, write the passport binding, and mark the asset attached. A stable operation receipt must make lost-response retries idempotent.
4. The canonical restore catalog must include only assets whose attachment state is committed and whose exact local-reference identity maps to one passport slot. It must still fail closed for attached-but-unmapped assets, duplicate mappings, or integrity mismatches.
5. A staged upload that is never attached needs a separate bounded reconciliation/expiry lifecycle. It must never be deleted by the existing whole-character worker merely because it is staged; any cleanup authorization must be separately scoped, fenced, and reference-checked.
6. For initial cloud character creation, create the metadata passport without advertising local-only reference images. Attach each verified image only through the same transactional attach operation. A partial attach result must be reported as partial; local IndexedDB blobs remain untouched and retryable.

### Temporary frontend safety gate

Until the staged/attached distinction and transactional attach operation exist:

- Existing cloud reference manifests may remain exactly unchanged while unrelated passport metadata is updated.
- Additions, removals, and asset rebinding are all blocked for existing cloud passports.
- New cloud passports are created with an empty referenceImages array; local reference images remain local and are not falsely represented as cloud-backed.
- This is a deliberate temporary limitation, not a claim that image backup is complete.

### Required disposable test cases

- New character creation with local images writes an empty cloud manifest until each asset is attached.
- Upload reservation, object upload, and verification can complete while the asset remains staged and absent from the canonical restore catalog.
- Failed attach leaves the passport version/manifest unchanged and leaves the asset staged/reconcilable.
- Successful attach atomically writes the slot binding and changes staged -> attached.
- Lost-response retry returns the same attach receipt and does not increment the character version twice.
- Concurrent attach attempts for one slot yield one winner; stale version conflicts leave the previous slot binding unchanged.
- Catalog restore ignores staged objects but rejects attached objects with missing/duplicate passport mappings.
- Staged expiry/cleanup races with attach in both lock orders; an asset cannot be deleted after attach commits.
- Account switch during upload/attach stops subsequent client actions; server ownership checks remain authoritative.

No database migration, backend route, worker, or production operation is introduced by this audit entry.
