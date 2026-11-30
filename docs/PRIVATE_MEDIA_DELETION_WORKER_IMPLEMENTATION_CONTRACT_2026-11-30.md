# Private media deletion worker implementation contract

Status: implementation contract only. No worker is wired into FastAPI or deployed.
Scope: private objects in the fixed Supabase Storage bucket `studio-media`.

## Trust boundaries
- The worker runs only in a separately deployed backend process; never in browser code or a FastAPI request handler.
- It uses a dedicated service-role credential from the worker environment. Never return it to clients, include it in task payloads, or log it.
- The asset owner and object path are loaded from trusted database rows, not accepted from a queue message or browser request.
- Before Storage I/O, validate owner UUID + canonical object path with `media_deletion_policy.validate_media_object_path`; bucket is a fixed constant, not task-controlled.
- Never follow arbitrary URLs or accept a bucket name from a job.

## Claim protocol
- Claim a bounded batch in a short database transaction using `FOR UPDATE SKIP LOCKED`.
- Eligible rows are pending/retry rows whose `available_at <= now()`, plus processing rows with expired leases.
- For each claim, atomically set state=processing, increment attempt_count and lease_generation, set a fresh cryptographically random lease_token and lease_expires_at.
- Commit before any network request. Do not hold a database transaction open during Storage I/O.
- Claim and finalize updates must be conditional on event id, processing state, lease token, and lease generation. If the conditional update affects zero rows, the worker has lost its lease and must not alter lifecycle state.
- Lease duration must exceed the bounded Storage request timeout with a documented safety margin. Renew leases only through a conditional fenced update if a future implementation needs longer operations.

## Storage operation
- Delete exactly one object at a time from `studio-media` using the canonical object path loaded from the database.
- Use a bounded HTTP timeout and bounded response body. Never log response bodies, credentials, signed URLs, or full object paths.
- Treat 200/204/404 as completed; 408/425/429/5xx as retryable; 401/403 as operator action; other 4xx as dead-letter. Unexpected statuses fail closed to operator review.
- Never retry invalid owner/path/bucket data. Quarantine it for operator review without calling Storage.

## Finalization
- Reopen a short transaction and update only if the current lease token and generation still match and the lease has not expired.
- On success, mark event and lifecycle completed and set completion timestamp.
- On transient failure, if attempts remain, mark retry and set a future available_at using bounded exponential backoff with full jitter; lifecycle remains hidden/pending deletion.
- On exhausted retries or permanent invalid request, mark dead_letter and preserve the asset as hidden. Do not restore visibility automatically.
- On 401/403, mark an operator-action state or dead-letter with a distinct safe error code and alert operators; never spin in an infinite retry loop.
- Record only safe error codes, attempt number, event id, timestamps, and durations. Avoid personal filenames, object paths, tokens, provider response text, and secrets.

## Runtime behavior
- Process one bounded batch per loop; add jitter between polls to avoid synchronized workers.
- Respect graceful shutdown: stop claiming new work, finish or safely release current leases, and let lease expiry recover abandoned tasks.
- Apply a strict concurrency cap and bounded connection pool.
- Worker health must expose liveness separately from readiness; readiness is false if required DB/Storage configuration is absent.
- Worker startup must not be imported as a side effect by the web application.
- No automatic schema creation or migrations at startup.

## Required tests before staging
- Atomic enqueue + lifecycle transition and rollback.
- Concurrent claims from two independent PostgreSQL connections.
- Expired lease reclaim and fencing against stale completion.
- Storage 404 idempotent success.
- Retryable 429/5xx, permanent 4xx, operator 401/403.
- Retry exhaustion and hidden-asset invariant.
- Malformed/cross-owner path rejected before any Storage call.
- Worker crash after Storage success but before DB finalize; retry receives 404 and completes safely.
- Database outage, Storage timeout, graceful shutdown, bounded concurrency.
- Secret/path redaction in structured logs.
- End-to-end test with mocked Storage adapter; no paid provider calls.

## Release gates
1. Review and test the worker implementation in an isolated branch.
2. Validate schema/RPC privileges and RLS on a disposable PostgreSQL/Supabase-compatible environment.
3. Exercise Storage adapter against a private test bucket, not production user assets.
4. Add staging-only metrics, alerts, and a manual kill switch.
5. Obtain explicit approval before any production migration, secret configuration, staging/production deployment, or worker activation.

This document is not an executable migration, does not create tables/functions, and does not enable deletion in production.
