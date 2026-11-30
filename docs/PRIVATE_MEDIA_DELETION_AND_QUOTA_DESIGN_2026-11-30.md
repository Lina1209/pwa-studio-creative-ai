# Private media deletion and abuse-control design
Date: 2026-11-30
Status: design only — not an executable migration or release approval
Branch: `feature/private-media-read-api-2026-11-30`

## Why deletion is not implemented as a direct DELETE
The current production `media_assets` table has no verified deletion state, cleanup outbox, retry counter, or worker lease. Storage deletion and Postgres row mutation are not one transaction. Deleting the row first can orphan a private object; deleting the object first can leave a visible metadata row whose bytes are gone. A best-effort compensating request is not a durable recovery mechanism.

Therefore this slice deliberately does **not** add a public delete endpoint and does not hard-delete rows or objects.

## Proposed deletion lifecycle
1. Authenticated creator requests deletion for an asset UUID.
2. API derives owner UUID from verified JWT and atomically calls a narrowly scoped, service-role-only database function.
3. Function verifies `(asset_id, owner_id)`, marks the asset `deletion_pending` (or writes a tombstone in a dedicated lifecycle table), and inserts one outbox event in the same transaction. Repeated requests are idempotent.
4. API immediately hides pending assets from normal list/get/download responses. Download rejects pending or deleted assets.
5. Dedicated worker claims outbox rows using a lease/claim token and bounded retry schedule. It validates the stored object path is under the verified owner prefix, deletes from the fixed private `studio-media` bucket, and treats Storage 404 as successful idempotent cleanup.
6. Worker marks the tombstone complete only after Storage confirms deletion (or 404). Transient failures retain the tombstone and retry with exponential backoff plus jitter.
7. Permanent failures move to a dead-letter state for administrator review; never silently restore visibility.
8. An admin audit record records actor, asset UUID, request time, completion/failure state, and correlation ID — never bearer tokens, signed URLs, or raw storage credentials.

## Required data model before implementation
- A lifecycle/tombstone record keyed by asset UUID, owner UUID, state, requested_at, completed_at, attempt_count, next_attempt_at, last_error_code (sanitized), and correlation ID.
- An outbox event with unique idempotency key, event type, payload limited to internal asset UUID/owner UUID, lease owner/token/expiry, attempts, and timestamps.
- Unique constraint preventing duplicate active deletion events for the same asset.
- Service-role-only function grants; no direct authenticated writes to lifecycle/outbox state.
- Retention policy for tombstones and dead-letter records, approved before deployment.

Do not add these columns to live `media_assets` or create these tables in production until the schema provenance and migration order are reconciled and a disposable staging project has passed the full lifecycle tests.

## API contract after the database/worker gate
- `DELETE /api/media/{asset_id}` — authenticated, owner-scoped, idempotent request; returns `202 Accepted` with state `deletion_pending`.
- `GET /api/media/{asset_id}` — returns 404 or a non-sensitive pending state according to final product UX; never reveals object path.
- `POST /api/media/{asset_id}/download` — rejects assets in any deletion state.
- No browser-supplied owner ID, bucket, object path, deletion state, or worker state is accepted.

## Quota and rate-limit design
- Enforce upload request-body ceiling before multipart parsing, not only after FastAPI has spooled the uploaded file. Allow bounded multipart overhead above the 50 MiB file limit; reject oversized Content-Length early and count streamed bytes when Content-Length is absent.
- Per-user limits must be shared across Render instances and restarts. Do not use process-local dictionaries or in-memory counters.
- Use a server-side atomic admission primitive (database RPC/transaction or a dedicated distributed rate limiter) with separate buckets for upload requests, upload bytes, download requests, and concurrent streams.
- Suggested initial policy for staging only: 10 upload attempts per 10 minutes per user; 500 MiB accepted upload bytes per rolling 24 hours; 60 download starts per 10 minutes; maximum 2 concurrent downloads. Tune using observed legitimate use and provider/storage limits before release.
- Enforce both user and platform-wide ceilings; fail closed when the limiter is unavailable for upload admission. Download policy may use a short, explicit grace only if approved.
- Return 429 with a generic message and bounded `Retry-After`; do not expose account-wide counters or other users' usage.
- Record minimal audit/telemetry: user UUID, operation, byte count, outcome, timestamp, correlation ID. Never log filenames if they may contain personal information, object paths, authorization headers, signed URLs, or file contents.

## Required acceptance tests
- Owner A cannot request deletion, inspect lifecycle state, or download Owner B's asset.
- Duplicate deletion requests create one effective cleanup event.
- Storage timeout, 5xx, worker crash, lease expiry, and retry all converge without making the asset visible again.
- Storage 404 is idempotent success; malformed or cross-owner paths are dead-lettered without deleting anything.
- Database failure before transaction commit creates no outbox event; Storage failure after commit leaves a retryable tombstone.
- List/get/download consistently hide pending/deleted assets.
- Concurrent workers cannot process the same live lease.
- Oversized Content-Length and chunked bodies are rejected before multipart parsing; exact-limit and limit-plus-one cases are covered.
- Rate limits are atomic across two independent API instances and survive process restart.
- No production Storage, schema, RLS, grants, Render settings, or user data are changed by this design document.

## Release gates
1. Reconcile live schema and migration history; create a disposable staging clone.
2. Implement and test lifecycle tables/RPCs on staging only.
3. Implement worker with lease/retry/dead-letter and observability.
4. Implement API endpoint and pre-parser request-size enforcement.
5. Verify frontend delete UX and pending state.
6. Run owner-isolation, retry, orphan, rate-limit, and Storage integration tests.
7. Obtain explicit approval before any production migration, Render change, merge, or deployment.
