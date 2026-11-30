# Generated media orphan cleanup worker cycle

Date: 2026-11-30  
Status: isolated worker-cycle implementation; not wired to FastAPI or scheduled.

## What is implemented

- `backend/app/services/generation_media_cleanup_worker.py` is a bounded, dependency-injected single-batch orchestrator.
- The repository is an explicit protocol. A future concrete adapter must call only the service-role-only 0017 claim/heartbeat/complete/fail RPCs and preserve lease tokens. No SQL connection or worker startup is created here.
- The Storage adapter validates the fixed private `studio-media` bucket and one owner-prefixed generated object path. `delete_status` returns only the HTTP status; it never exposes response bodies.
- Success is idempotent for 200/204/404.
- 408/425/429/5xx and transport errors are retryable with full-jitter exponential backoff, minimum 1 second and maximum 6 hours.
- 401/403 are non-retryable operator-action outcomes; other 4xx and malformed/cross-owner paths are dead-letter candidates.
- A stale lease returned by the repository is counted separately and never reported as success.
- Batch size and lease bounds match proposal 0017: 1–20 items and 30–1800 seconds.
- The cycle has no infinite loop, scheduler, database connection, API route, or application import side effect.

## Trust boundaries

- The worker ID is server configuration, not browser input.
- Owner ID and object path must originate from the private cleanup queue.
- Before network I/O, the worker verifies that the path belongs to the claim's owner and matches the strict generated-object format.
- The Storage adapter fixes the bucket; no prefix deletion, arbitrary URL, signed URL, or provider URL is accepted.
- Error response bodies, credentials, and exception text are not persisted by the cycle.

## Tests

- Success, missing-object idempotency, transient HTTP statuses, permanent failures, 401/403 operator action, transport failures, cross-owner paths, malformed paths, stale completion/failure, and claim bounds.
- Fixed-bucket Storage adapter tests, including status-only handling of upstream errors.
- Tests are run in the existing isolated generation-media workflow.

## Not implemented / not enabled

- No concrete Postgres/Supabase repository adapter is wired to 0017.
- No scheduler, worker process, deployment, secret configuration, live Storage calls, or production cleanup activation.
- No production database or Storage changes.
- Before activation, add adapter integration tests against disposable PostgreSQL 17, a private test bucket, process shutdown/concurrency behavior, metrics/alerts, and a manual kill switch.

This module is an implementation slice only; it must not be started from the web application or used against production until the remaining release gates are reviewed and separately approved.
