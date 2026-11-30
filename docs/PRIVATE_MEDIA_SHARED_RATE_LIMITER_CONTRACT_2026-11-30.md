# Private media shared rate-limiter contract
Date: 2026-11-30
Status: design contract only — no executable migration, RPC, or runtime enforcement
Branch: `feature/private-media-read-api-2026-11-30`

## Why this is a separate gate
The current API runs on Render and may have multiple instances or restart at any time. A Python dictionary, process-local semaphore, or per-instance counter would reset on restart and allow the effective limit to multiply with the number of instances. No verified production table or RPC currently provides atomic media quota admission. Therefore the API must not claim that user quotas are enforced yet.

This document defines the interface required before enabling upload/download rate limits. It does not change Supabase, Render, permissions, storage, or user data.

## Policy defaults for isolated staging only
These are initial test values, not final product promises:
- Upload attempts: 10 per user per rolling 10 minutes.
- Accepted upload bytes: 500 MiB per user per rolling 24 hours.
- Download starts: 60 per user per rolling 10 minutes.
- Concurrent downloads: at most 2 per user.
- Upload file ceiling remains 50 MiB; request-body middleware allows up to 51 MiB for multipart overhead.

Enforce separate platform-wide ceilings as an additional admission layer. Platform ceilings must be configured by operators and must never be inferred from a user's allowance.

## Required atomic server-side interface
A future database adapter may expose these narrowly scoped service-role-only operations:

### 1. `admit_media_upload(owner_id, request_id, byte_count, now)`
- Accept only a verified UUID owner, server-generated request UUID, and positive byte count <= 50 MiB.
- Serialize admission for the owner (and platform bucket) so concurrent API instances cannot race.
- Evaluate rolling 10-minute upload-attempt count and rolling 24-hour accepted-byte sum.
- Count attempts at admission to prevent invalid-upload floods; count bytes only after all file checks pass and immediately before Storage write.
- Persist a unique idempotency key for each request so retrying the same request cannot double-charge the byte budget.
- Return only `allowed`, a bounded `retry_after_seconds`, and a coarse reason code (`attempt_limit`, `byte_quota`, `platform_limit`, `temporarily_unavailable`). Never return another user's usage.
- If the limiter is unavailable, fail closed with 503 before Storage write. If denied, return 429 with a bounded Retry-After.

### 2. `acquire_media_download(owner_id, asset_id, request_id, now)`
- Verify ownership in the same trusted transaction or accept only a server-verified asset-owner pair.
- Atomically enforce rolling 10-minute download starts and maximum 2 active streams.
- Create a random lease token and expiry; only its hash is stored.
- Return an opaque lease handle, allowed flag, and bounded retry delay. Never return a Storage path or URL.
- A repeated request_id must not create a second lease.

### 3. `release_media_download(owner_id, request_id, lease_token_hash, outcome, now)`
- Release only the matching live lease for the same owner and request.
- Be idempotent; duplicate release is a no-op.
- Expired leases are reclaimed by the next admission or a cleanup worker.
- A client disconnect, upstream error, and normal completion must all release the lease in a `finally` path.

## Data model requirements
- Append-only event rows for upload attempts, accepted upload bytes, and download starts, keyed by owner UUID and request UUID.
- Unique constraints on (operation, request_id) to make retries idempotent.
- Download lease rows with owner UUID, asset UUID, request UUID, hashed lease token, expiry, and released_at.
- Indexes by (owner_id, event_at) and lease expiry; retention/partitioning policy must be defined before production.
- Use database time for window boundaries; do not trust client clocks.
- Store no filename, raw object path, signed URL, bearer token, file bytes, or other users' usage in limiter records.

## Security and operational requirements
- Functions use a fixed safe search_path, validate all inputs, and are executable only by service_role. Revoke execute from PUBLIC, anon, and authenticated.
- The API obtains owner_id only from the verified JWT. Browser-supplied owner, limits, event timestamps, or lease state are ignored.
- Use a single shared database transaction/advisory-lock strategy so limits hold across concurrent instances.
- Bound lock wait and database statement timeouts. Limiter failure must never silently fall back to local memory.
- Return generic 429/503 messages; include Retry-After only when a bounded value is available.
- Telemetry may record operation, owner UUID, byte count, outcome, timestamp, and correlation ID. Never log credentials, object paths, file contents, or personal filenames.
- Keep upload/download response headers private and no-store.

## API integration order
1. Verify a disposable staging database has the exact reviewed RPC and table definitions.
2. Add a server-only adapter with typed result validation and fixed timeouts.
3. Call upload-attempt admission before expensive parsing/provider/storage work where possible; call byte admission after signature/size validation and before Storage write. Use one request UUID throughout.
4. Acquire download lease after owner-scoped metadata lookup and before opening the Storage stream.
5. Release lease in generator `finally` on success, disconnect, and upstream failure; keep a bounded lease expiry as crash recovery.
6. Add two-independent-client concurrency tests, restart tests, idempotency tests, rolling-window boundary tests, DB outage fail-closed tests, and stream cancellation tests.
7. Tune thresholds from staging telemetry before any production rollout.

## Explicit non-goals
- No process-local limiter or in-memory semaphore.
- No production migration or RPC call.
- No change to current 50 MiB file/body limits.
- No new Render environment variables or service.
- No change to current authenticated browser grants or Storage policies.
- No deletion endpoint, tombstone table, worker, antivirus, or public publishing.
- No merge, deployment, or live Supabase write.

## Release gate
Until the shared adapter and disposable-staging integration tests exist, quotas and rate limits are **not implemented**. The existing upload body-size guard is a request-size safety control only; it is not a per-user quota.
