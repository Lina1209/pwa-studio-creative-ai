# Character Reference Atomic Attach — Transaction Design

Status: design only. No migration, route, worker, UI wiring, or production operation is implemented by this document.

## 1. Scope and non-goals

This milestone makes a verified, staged character-reference upload become a passport reference through one server-only database transaction.

It is deliberately narrower than image replacement:
- Attach adds a new logical reference slot. It never silently overwrites an existing slot.
- Replacing an existing slot remains a separate future transaction with its own old-asset tombstone and replacement cleanup event.
- Upload reservation, object upload, and independent byte verification remain separate phases.
- The browser never receives service-role authority, never writes attachment state directly, and never deletes Storage objects.
- This work does not activate a worker or execute a migration against live Supabase.

Primary invariant:

> A media asset is part of the canonical cloud character library only after a verified asset and its exact logical passport slot are committed together. A staged upload is never represented as an attached reference.

## 2. Existing facts verified on the feature branch

1. Upload reservation creates a `media_assets` row in `pending_upload`, with immutable owner, character, bucket, object key, MIME, size, dimensions, SHA-256, operation ID, and a verification outbox event.
2. Object upload advances the media lifecycle to `object_uploaded`.
3. Only the independent verification completion RPC can transition the asset to `ready`, after comparing the stored object fingerprint with the reservation.
4. Migration 0025 binds one immutable `local_reference_id` to one asset per owner and character.
5. Character passports store `reference_data.referenceImages[]`. Legacy entries use `id`; v2 entries use `slot_id` and `asset_local_reference_id`.
6. Character updates use a positive monotonic `version`, lock the character row, reject active whole-character cleanup, and compare the expected version.
7. Character passport and media metadata triggers use exact-object advisory transaction locks derived from `hashtextextended(owner_id || ':' || bucket || ':' || storage_path, 0)`.
8. The upload verification completion path obtains a character `FOR KEY SHARE` before outbox/media locks. Whole-character cleanup obtains the character lock before its child media rows.
9. The current media catalog returns multiple upload lifecycle states. Restore currently treats an unmapped catalog asset as an integrity failure. This is why staged assets must be separated from attached assets.
10. The current frontend deliberately creates new cloud passports with an empty reference manifest and blocks manifest additions/removals/rebinding until a transactional server operation exists.

## 3. Separate upload lifecycle from attachment lifecycle

Do not overload the existing `media_assets.status` field. It describes byte-upload/verification/cleanup lifecycle and must retain its current meaning.

The feature migration should introduce an independent attachment state, for example:

- `staged`: upload has been reserved/uploaded/verified, but no passport slot has been committed;
- `attached`: the asset is referenced by exactly one logical slot in the owning character passport;
- `reconciliation_required`: an invariant mismatch was detected; excluded from canonical restore and never eligible for automatic deletion by the existing whole-character cleanup path.

Recommended additive metadata:
- `attachment_status` with a constrained set of values;
- `attached_at` nullable timestamp;
- `attachment_operation_id` nullable UUID.

New upload reservations begin as `staged`. Verification changes only the existing upload `status` to `ready`; it does not attach the asset.

### Legacy backfill rule

The migration must not blindly mark every historical row attached.

For each existing asset, resolve its owner + character + `local_reference_id` against exactly one passport reference:
- legacy `{id,name,type}`: `id` is both slot identity and asset-local identity;
- v2 `{slot_id,asset_local_reference_id,name,type}`: use the explicit immutable asset-local identity.

Only an exact one-to-one match may be backfilled as `attached`. Unmapped, duplicate, malformed, ambiguous, foreign-character, or non-ready rows remain non-canonical and must be surfaced for reconciliation rather than guessed. The migration must be tested against empty, legacy, v2, and mixed fixtures before it is considered safe.

## 4. Atomic attach API contract

Proposed server-only RPC:

```sql
pwa_attach_character_reference_v1(
  p_owner_id uuid,
  p_character_id uuid,
  p_expected_character_version bigint,
  p_slot_id text,
  p_asset_local_reference_id text,
  p_operation_id uuid,
  p_expected_sha256 text,
  p_expected_size_bytes bigint,
  p_expected_file_type text,
  p_display_name text
)
```

The backend derives `p_owner_id` only from the verified bearer identity. It validates request shape and invokes the RPC with the service role. The browser must never call this RPC directly.

The client sends no asset UUID, bucket, object key, or Storage path. The RPC resolves the asset by authenticated owner + character + exact `local_reference_id`; the database remains authoritative for the asset UUID and object metadata.

### Request validation

Reject null or malformed identifiers, invalid UUID operation IDs, invalid slot IDs, malformed SHA-256, unsupported MIME, invalid byte size, blank/oversized display name, and invalid expected version.

The slot ID must be unique within the character passport. The asset-local identity must resolve to exactly one asset for the same owner and character. The same operation ID cannot be reused with a different request.

### Transaction steps

1. Validate scalar input before taking locks.
2. Lock the exact owned character row `FOR UPDATE`. If absent, return a non-disclosing not-found result. Reject if `cleanup_operation_id` is set.
3. Look up an existing attachment receipt for `(owner_id, operation_id)`. If present, compare every bound request field. If identical, return the stored committed result even if the character version has advanced since the original commit. If different, return a hard idempotency conflict.
4. Compare `characters.version` with the expected version. A mismatch returns a conflict without changing the passport, asset, receipt, or any outbox row.
5. Resolve the staged asset by `owner_id + character_id + local_reference_id`; lock it `FOR UPDATE`. Require exactly one row, `status='ready'`, `attachment_status='staged'`, no cleanup marker, and the expected SHA-256, size, and MIME. The verifier, not this RPC, is the only authority that can make bytes ready.
6. Parse `reference_data.referenceImages` without rewriting unrelated passport keys. Normalize legacy and v2 entries using the established compatibility rules. Require a valid array, no duplicate slot IDs, no duplicate immutable asset-local identities, and no existing entry for the requested slot or asset identity.
7. Construct one v2 entry preserving the new stable logical slot and immutable upload identity. Append it without altering existing entries or unrelated passport metadata.
8. Before writing the passport, derive the complete set of object keys touched by the current and resulting passport plus the staged asset. Acquire all exact-object advisory transaction locks in one deterministic global order (bucket, then storage path, using the existing hash derivation). This avoids acquiring the new asset lock after a trigger has already acquired other passport-key locks.
9. Revalidate the passport/asset mapping after locks are held. Confirm the staged object key is canonical for this owner and character and that no existing slot or other asset already binds the same identity.
10. Update the character passport and increment its version exactly once. The existing reference guard may reacquire transaction advisory locks already held by this transaction; it must not encounter an inverted lock order.
11. Set the asset attachment metadata to `attached`, record the operation ID and timestamp, in the same transaction.
12. Insert the immutable operation receipt, binding owner, character, operation ID, expected version, resulting version, slot ID, asset-local identity, and expected fingerprint. Store the exact committed response.
13. Commit and return the committed character version and attachment receipt. Any failure rolls back the passport write, version increment, attachment state, and receipt together.

No cleanup event is inserted by attach. A staged asset that is never attached is handled later by a separate bounded reconciliation/expiry design, not by whole-character deletion logic.

## 5. Idempotency receipt

Use a dedicated server-only receipt table with:
- primary key or unique key on `(owner_id, operation_id)`;
- character ID;
- canonical request fields or a canonical request hash plus explicit audit fields;
- slot ID and asset-local identity;
- expected and resulting character versions;
- verified fingerprint (SHA-256, size, MIME);
- committed response JSON and timestamp.

The receipt must be immutable to browser roles. Replaying the same operation with the same normalized input returns the original result and does not increment the version twice. Reusing the operation ID with any changed owner, character, version, slot, identity, or fingerprint is a conflict. Concurrent identical calls serialize on the character row; only the first inserts the receipt.

## 6. Canonical catalog and restore behavior

The canonical restore catalog must return only assets satisfying all of the following:
- owner and character match the authenticated owner and requested character;
- upload lifecycle status is `ready`;
- attachment state is `attached`;
- the exact `local_reference_id` maps to exactly one passport slot;
- immutable fingerprint metadata is valid.

Staged and reconciliation-required assets must not appear as attached references and must not cause a valid restore to fail merely because they are not yet mapped. They should be available through a separate bounded, owner-scoped reconciliation/status view that never returns Storage paths.

Fail closed for attached-but-unmapped assets, duplicate slot IDs, duplicate asset-local identities, multiple catalog matches, cross-character mappings, invalid fingerprints, or an attached asset whose passport slot is missing. Never infer a mapping from filename, array order, or client-supplied asset UUID.

## 7. API boundary and response semantics

Add a narrowly scoped authenticated route only after the database transaction and disposable PostgreSQL tests are complete.

- Require a valid bearer token and derive owner ID from its verified subject.
- Use the existing owner/character lookup and validation conventions.
- Validate the request with a strict schema; reject unknown fields.
- Call only the new attach RPC through the service-role repository.
- Return private/no-store headers.
- Return the committed character version, slot ID, immutable local reference identity, attachment state, and operation receipt identifier; do not expose object keys, service credentials, or signed URLs.
- Map stale version/slot conflicts to HTTP 409, invalid payload to 422, and non-disclosing missing resources to 404.
- A lost HTTP response is recovered by retrying the same operation ID and exact input.

## 8. Required disposable PostgreSQL and API test matrix

All SQL tests must run only against disposable CI PostgreSQL. No live Supabase access is permitted.

1. New character with local-only images creates an empty cloud reference manifest.
2. Reservation and object upload remain staged and absent from the canonical restore catalog.
3. Verification can set upload status to ready without changing attachment state.
4. Successful attach atomically appends one v2 passport entry, increments version once, and changes staged -> attached.
5. Failure between passport update and attachment update/receipt insertion rolls back all writes.
6. Same operation ID + identical request returns the original result and does not increment version again.
7. Same operation ID + changed request returns conflict and leaves all state unchanged.
8. Two concurrent identical attaches produce one receipt and one version increment.
9. Two different attaches from the same expected character version: one succeeds; the other conflicts.
10. Duplicate slot ID, duplicate local-reference identity, malformed legacy/v2 entry, or malformed manifest rejects without mutation.
11. Asset not ready, upload_failed, cleanup_pending, deleted, wrong fingerprint, wrong owner, wrong character, or ambiguous local-reference mapping rejects.
12. Existing legacy entries and v2 entries survive byte-for-byte semantically; unrelated passport keys remain unchanged.
13. Catalog omits staged and reconciliation-required rows but includes exact attached mappings.
14. Catalog rejects attached-but-unmapped and duplicate mappings.
15. Attach racing whole-character cleanup: whichever acquires the character lock first determines the outcome; no attached pointer can be added after cleanup intent commits.
16. Attach racing a versioned metadata edit: optimistic versioning prevents lost updates.
17. Attach and upload-verification completion follow the documented character -> outbox/media lock order without deadlock.
18. Overlapping passport object-key sets exercise deterministic advisory-lock acquisition in two sessions.
19. Account switch in the browser stops subsequent client steps; server ownership remains authoritative.
20. New-character partial attach is reported as partial; local IndexedDB blobs remain untouched and retryable.

## 9. Rollout gates

The feature branch now contains the narrow authenticated attach route and the backup UI coordinator. This is an isolated development integration, not a production release.

Production rollout remains blocked until all gates pass:
- migration review confirms constraints, legacy quarantine (not guessed backfill), RLS, grants, SECURITY DEFINER search path, and trigger compatibility;
- operation receipt uniqueness, replay semantics, and service-role-only append privileges are tested;
- route-level auth, owner fencing, strict validation, conflict, and idempotency tests pass;
- disposable PostgreSQL rollback, identical-retry race, and competing-version race tests pass;
- the catalog/restore contract proves staged and reconciliation-required assets are excluded and attached assets map exactly;
- attach-vs-cleanup, attach-vs-versioned-edit, attach-vs-verification, and overlapping advisory-key races are covered;
- browser account-switch, interrupted upload, partial attach, and retry behavior passes end-to-end;
- a separate read-only review confirms no production schema, secrets, Render service, or live Supabase changes.

A separate explicit approval is required before any production migration, deployment, or live-data operation.

## 10. Remaining implementation order

1. Implement a read-only legacy reconciliation preview and its exact, all-or-none confirmation transaction, following `docs/TECH_LIBRARY/CHARACTER_MEDIA_STAGED_EXPIRY_AND_LEGACY_RECONCILIATION_DESIGN.md`.
2. Separately implement staged-asset expiry reservation and its dedicated worker protocol. Do not reuse the whole-character cleanup claim/finalize path.
3. Design replacement/removal as a separate atomic transaction with cleanup receipts. Do not reuse the whole-character cleanup worker.
4. Only after all release gates and separate approval may production migration/deployment be considered.

## 11. Feature-branch implementation snapshot

The following is implemented on `feature/character-library-foundation` only:

- Migration `0027` adds `staged`, `attached`, and `reconciliation_required` states. Existing media rows are quarantined as `reconciliation_required`; no legacy slot mapping is inferred. New rows default to `staged`.
- Migration `0028` adds the service-role-only `pwa_attach_character_reference_v1` transaction. It locks the character first, validates the exact owner/character/local-reference identity and verified fingerprint, acquires the relevant object locks in deterministic order, appends one v2 slot, increments character and media versions once, changes staged -> attached, and inserts the idempotency receipt in the same transaction.
- The authenticated route is `POST /api/characters/{character_id}/references/attach`. The browser never receives the service-role key or storage object path.
- The status endpoint reports attachment lifecycle state; the canonical restore catalog returns only ready, attached assets with a stable local-reference mapping.
- The feature-branch backup flow creates an empty cloud manifest, then uses `character-media-backup-coordinator.js` to read owner-scoped IndexedDB Blobs, upload, wait for exact server verification, and atomically attach each new image sequentially. The coordinator preflights the six-image limit before reading/uploading, preserves local Blob IDs independently from stable cloud slot/asset IDs, and skips slots already present in a refreshed cloud manifest. Local IndexedDB blobs are never deleted or rewritten. Partial progress and a committed attachment with a lost response are safely retryable.
- `app.js` now delegates the media phase to this shared coordinator; it refuses a new cloud slot unless the matching owner-scoped local Blob descriptor exists. The coordinator is loaded before `app.js` and included in the versioned offline shell cache.
- Disposable CI coverage includes foundation constraints, transaction rollback, fingerprint rejection, idempotent replay, changed-input conflict, stale-version conflict, media/character version increments, service-role grants, and two-session races for identical retries, competing attaches, attach-vs-cleanup in both lock orders, attach-vs-versioned-edit in both lock orders, and attach-vs-upload-verification in both lock orders. A separate collision case also proves that two different local references cannot alias the same physical Storage object; SQLSTATE 23505 is mapped to an API 409 conflict. The verification race also proves a premature attach aborts without mutation and succeeds on retry after verification completes.
- Code-bearing commit `ac5901b` completed all three CI jobs successfully: backend unit tests, real-browser Playwright tests, and disposable PostgreSQL integration. Browser coverage includes partial multi-image attachment, retry after a lost attach response, account-switch fencing, owner-scoped IndexedDB reads, local Blob preservation, and offline shell cache coverage. PostgreSQL coverage includes migrations 0027/0028, atomic rollback/idempotency checks, all four attach concurrency harnesses, and existing cleanup/version race suites. No live services were used.
- No live Supabase migration, Render change, production secret change, deployment, or PR merge was performed.
