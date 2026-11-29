# Character Media: Staged Expiry and Legacy Reconciliation Design

Status: design only. No migration, worker, API route, schedule, or production behavior is implemented by this document.

Scope: safely reclaim verified uploads that were never attached to a character passport, and separately reconcile old media rows quarantined by migration 0027. These are two different workflows and must not share an implicit state transition.

## 1. Current verified baseline

- Migration 0027 adds `media_assets.attachment_status` with `staged`, `attached`, and `reconciliation_required`. Existing rows are set to `reconciliation_required`; the migration deliberately does not infer old passport-to-asset links.
- New upload reservations default to `staged`. A media row becomes `ready` only after the server-side verification outbox flow has checked the stored object and its fingerprint.
- Migration 0028 attaches one verified staged asset atomically: character row lock first, then relevant media rows, manifest update, character/media version increments, `staged -> attached`, and immutable attach receipt in one transaction.
- The attach RPC refuses to extend a passport whose existing manifest cannot be matched exactly to ready/attached media rows. Legacy rows in `reconciliation_required` are not silently promoted.
- Migration 0019 currently implements whole-character cleanup. Its request RPC marks the character's cleanup intent and tombstones its complete child asset set. Its claim/completion RPCs require that character cleanup intent and therefore are not a per-asset staged-expiry API.
- `media_lifecycle.py` and `media_outbox.py` are pure domain state machines. `media_storage_delete.py` is a narrow Storage primitive, not a worker. The backend Docker command starts Uvicorn only; there is no deployed media worker or scheduler in this repository configuration.

## 2. Workflow A — expire abandoned staged uploads

### 2.1 Eligibility

A candidate must satisfy every condition:

1. `media_assets.status = 'ready'`.
2. `media_assets.attachment_status = 'staged'`.
3. The asset is associated with an existing owner-matched character that has no `cleanup_operation_id`.
4. The exact immutable asset identity is absent from that character's current `referenceImages` manifest. Legacy `{id}` entries and v2 `{slot_id, asset_local_reference_id}` entries must both be parsed explicitly.
5. There is no attach receipt for the asset/operation and no other owner-scoped media or character metadata reference to its exact object key.
6. The upload-verification outbox event has reached `delivered`; an asset with pending, claimed, or dead-letter verification work is not eligible.
7. The asset has remained staged beyond a retention period measured from successful verification, not merely from reservation creation.

Recommended initial retention: 30 days after verification. Keep the interval configurable and expose it in the dry-run report. Do not make the first implementation an aggressive or unreviewed periodic delete.

### 2.2 Verification timestamp

The current schema does not have a dedicated `ready_at` timestamp. Add one in a future feature migration and set it exactly once when `pwa_complete_media_upload_verification` commits `object_uploaded -> ready`. An idempotent verification retry must not reset the timestamp.

Create a partial candidate index for ready staged rows ordered by `ready_at`, owner, character, and asset ID. The candidate query must be bounded and keyset-paginated; do not scan or materialize the entire media table in one worker request.

### 2.3 Atomic expiry reservation

Introduce a service-role-only RPC such as `pwa_request_staged_media_expiry_v1`. Its input should contain only owner ID, character ID, asset ID, expected media version, and a generated operation ID. Never accept a bucket or storage path from the caller.

Transaction requirements:

1. Lock the owner-matched character row first, matching the lock order used by attachment and whole-character cleanup.
2. Lock the exact media row second; verify owner, character association, expected version, `ready`, `staged`, and expiry cutoff.
3. Re-read the passport manifest under the character lock. If the asset identity is present, abort without mutation. If the manifest is malformed or identity resolution is ambiguous, abort and report for reconciliation.
4. Acquire the same owner/bucket/object-key advisory lock used by the existing media cleanup guards.
5. Recheck all media-row, metadata, and character references to the exact object key. A shared or ambiguous object is never deleted.
6. Set the media lifecycle to `cleanup_pending`, increment its version, and insert an idempotent outbox event in the same transaction.
7. Do not set `characters.cleanup_operation_id`; expiring one abandoned image must not lock or delete the character.
8. Do not change the passport manifest or create an attachment receipt.

Use a distinct event type such as `media_staged_asset_expiry_requested`. Do not disguise a per-asset expiry as the existing whole-character `media_cleanup_requested` operation: current claim and completion RPCs require the character-wide cleanup operation ID.

### 2.4 Claim, delete, and completion

Use a separate service-role RPC family for this event type, or a deliberately generalized cleanup protocol with an explicit immutable cleanup scope. The first option is safer and easier to audit.

- Claim with a fresh fencing token and bounded lease. Lock character first, then asset; recheck `cleanup_pending`, staged attachment state, absence from the passport, and absence of cross-scope references before returning the exact object key.
- The worker may call the existing exact-object Storage delete primitive only after a valid claim. A 404 is idempotent success.
- Completion must verify the exact event ID, owner, asset ID, and unexpired claim token. Then mark the media row `deleted`, detach it from the character catalog, and acknowledge the event atomically.
- Retry uses bounded backoff and the same fencing token. Exhaustion moves the event to dead letter and leaves the row `cleanup_pending`; never mark an object deleted merely because retries were exhausted.
- A dead-letter item requires an operator-visible alert and a safe manual retry path. It must not be silently forgotten.

### 2.5 Concurrency rules

- If attachment locks the character first, it commits `staged -> attached`; expiry subsequently sees `attached` and declines.
- If expiry locks the character first, it commits `ready/staged -> cleanup_pending`; attachment subsequently fails because the asset is no longer ready/staged.
- Whole-character cleanup and staged expiry must serialize on the same character row. If whole-character cleanup intent exists, staged expiry defers to it.
- A claimed expiry worker must recheck the exact object key immediately before deletion through its fenced claim protocol. No browser path may delete or overwrite Storage objects.

## 3. Workflow B — reconcile legacy media without guessing

### 3.1 Read-only preview first

Create a read-only, owner-scoped reconciliation preview. For each character, parse the passport manifest and build an exact identity set:

- Legacy descriptor `{id}`: candidate slot identity and asset local-reference identity are both that exact `id`.
- V2 descriptor `{slot_id, asset_local_reference_id}`: preserve both exact values.
- Match only media rows with the same `owner_id`, `character_id`, and exact `local_reference_id`. Do not match by filename, display name, timestamps, guessed UUID fragments, storage path similarity, or image appearance.
- Verify each candidate is `status = 'ready'`, is currently `reconciliation_required`, has the expected private bucket and owner/character-scoped object-key shape, and has complete server-verified SHA-256, size, MIME, and image dimensions.
- Enforce one-to-one mapping: no duplicate manifest slot, no duplicate asset identity, no media row reused by two slots, and no two logical identities resolving to one physical object key.
- Verify the manifest's complete referenced set. Missing rows, duplicate rows, malformed descriptors, unverified fingerprints, cross-character references, or ambiguous object keys make the character non-reconcilable automatically.
- Extra owner/character media rows that are not referenced by the passport remain `reconciliation_required`; they are not silently attached. They do not invalidate an otherwise exact manifest match unless they alias a referenced object key or make the mapping ambiguous.

The preview must expose counts and safe reason codes, never private Storage paths or signed URLs. It performs no writes and no Storage reads/deletes.

### 3.2 Explicit all-or-none confirmation

Introduce a separate service-role-only RPC such as `pwa_reconcile_legacy_character_references_v1`. Require owner ID, character ID, expected character version, manifest fingerprint, and a fresh operation ID.

Inside one transaction:

1. Lock the owner-matched character row.
2. Recompute the canonical manifest fingerprint and exact candidate set; do not trust preview results supplied by the client.
3. Lock all matched media rows in deterministic ID order.
4. Revalidate every identity, status, fingerprint, owner/character association, private object-key shape, and cross-scope object-key uniqueness.
5. If any entry fails, roll back the entire character reconciliation. Never partially attach the easy subset.
6. Mark only the exact matched rows `reconciliation_required -> attached`, set `attached_at` and `attachment_operation_id`, and increment media versions.
7. Increment the character version once to fence stale clients, while leaving its passport JSON unchanged.
8. Insert a dedicated append-only reconciliation receipt containing the operation ID, request/manifest fingerprint, exact matched asset IDs, counts, and resulting character version.

Do not reuse `character_reference_attach_receipts` for reconciliation: that table proves a new upload was attached with a verified request fingerprint. Reconciliation is a different operation with a different proof contract.

### 3.3 Ambiguous legacy data

- If `local_reference_id` is missing or does not exactly match a passport descriptor, leave the row quarantined.
- If the old passport contains a descriptor without a corresponding asset row, leave the passport and asset rows unchanged and report the mismatch.
- If a candidate is not `ready` or lacks server-verified integrity metadata, do not promote it.
- If multiple assets or object keys could match, do not choose one automatically.
- Do not create fake attachment receipts or backfill guessed identities.
- A user may later recover an unresolved slot through a separately designed explicit replacement/re-upload flow. That flow must have its own atomic replacement transaction; it is not part of legacy reconciliation.

## 4. API and operational boundaries

- Preview and confirmation routes must be authenticated and owner-scoped. The browser receives only safe status/reason information, never service-role credentials or raw object keys.
- All mutations remain service-role-only RPCs with row locks, deterministic lock order, idempotency receipts, and read-back verification.
- The expiry executor must be a separately deployed worker process. Do not add it to the API startup path or assume that Uvicorn runs it.
- Until a worker is separately implemented, deployed, monitored, and tested, staged expiry remains disabled. A SQL candidate query alone is not a cleanup system.
- Legacy reconciliation may be exposed as an explicit user-confirmed operation only after preview, transaction, receipt, and rollback tests pass.
- No migration, cron, worker, Render service, live Supabase change, or production rollout is authorized by this design document.

## 5. Required test matrix before implementation is considered complete

### Staged expiry
- Not old enough; not ready; not staged; verification event not delivered; character cleanup already requested.
- Exact passport pointer exists; malformed manifest; missing character; wrong owner/character; cross-scope pointer; duplicate object key.
- Expiry reservation versus attachment in both lock orders.
- Expiry reservation versus whole-character cleanup in both lock orders.
- Stale expected media version; duplicate operation replay; changed-input operation conflict.
- Claim token mismatch, expired lease, worker crash after claim, Storage 404, retry, dead-letter, and completion replay.
- Verify no object is deleted and no row is tombstoned when any reference or ambiguity is found.

### Legacy reconciliation
- Exact one-to-one legacy and v2 mappings.
- Missing media row, extra media row, duplicate slot, duplicate asset identity, duplicate physical object key.
- Wrong owner, wrong character, wrong local reference ID, malformed path, non-ready status, incomplete fingerprint, and existing attached row.
- One bad entry rolls back all rows for that character.
- Concurrent versioned edit, atomic attach, whole-character cleanup, and staged expiry.
- Idempotent replay returns the original receipt without another version increment.
- Preview is read-only and does not reveal object paths.

## 6. Implementation order

1. Keep this document as the design boundary; do not add scheduler or delete behavior yet.
2. Implement read-only legacy reconciliation preview and test it against disposable PostgreSQL fixtures.
3. Implement the all-or-none reconciliation RPC and dedicated receipt table, with full race/rollback tests.
4. Separately implement staged-expiry timestamp/index, candidate preview, and atomic reservation RPC.
5. Only then implement a dedicated worker and expiry claim/complete protocol, with object-key and race tests.
6. Require a separate review and approval before any production migration or Render worker deployment.
