# Media upload reliability — isolated implementation plan

Status: test-only branch. No production database, Storage bucket, Render service, or migration was changed.

## Covered by the current test additions

- A Storage HTTP failure does not proceed to the media metadata insert.
- A Storage timeout attempts compensation against the exact generated object path.
- A failed compensating DELETE is logged and does not replace the original upload failure returned to the caller.
- A successful Storage upload followed by an empty metadata response triggers compensation.
- Existing tests continue to cover metadata insert failure and ordinary timeout compensation.

## Important limitation: compensation is not durable recovery

The upload currently generates a new random object path for every request. If Storage accepted an upload but the response was lost, a compensating DELETE is attempted. If that DELETE also fails, the application only logs the condition. A process restart loses any in-memory knowledge of the orphan.

Do not add blind automatic retries to the Storage POST: a retry may create another object or make the outcome harder to reconcile. Do not claim exactly-once upload semantics.

## Idempotency design required before implementation

A reliable idempotency contract needs a durable server-side record, not just a browser-generated filename:

1. Client supplies a high-entropy idempotency key scoped to the authenticated owner and upload operation.
2. Server atomically creates or reads a reservation row with a unique constraint on (owner_id, idempotency_key).
3. Reservation records a request fingerprint (declared MIME, size, optional project ID and content digest), generated object path, state, and expiry.
4. Reusing the same key with a different fingerprint returns a conflict; reusing it with the same fingerprint returns the existing completed result or the in-progress state.
5. The object path is allocated once and reused only under a safe reconciliation procedure.
6. Finalization records the media asset ID and terminal state. Expired reservations are reconciled by a worker.

A migration and atomic RPC are needed to enforce this under concurrent requests. Do not rely on a read-then-insert sequence in application code.

## Orphan reconciliation design

Use a durable upload-operation/outbox table to record the generated object path before Storage is called. Record state transitions such as reserved, uploading, stored, metadata_saved, cleanup_pending, cleanup_done, and dead_letter.

A worker should:
- claim work with row locking / SKIP LOCKED;
- inspect the exact object path and metadata row before acting;
- retry transient Storage failures with bounded exponential backoff;
- treat 404 on cleanup as idempotent success;
- never delete an object if a metadata row or a live reference points to it;
- preserve attempts, timestamps, last error category, and an admin-visible alert;
- require an explicit retention policy before purging tombstones.

Do not run a bucket-wide destructive sweep based only on object age or filename.

## Release gates

- Migration and RPC tested on disposable PostgreSQL/Supabase-compatible schema.
- Concurrency tests prove a single reservation for duplicate owner/key requests.
- Fault-injection covers lost Storage response, lost metadata response, process interruption, and cleanup outage.
- Two-owner tests prove keys and objects cannot cross account boundaries.
- Staging-only private Storage roundtrip and recovery-worker test.
- Production rollout only after explicit approval and live-schema preflight.
