# Generation worker runner checkpoint — 2026-12-03

## Implemented

- Added `GenerationWorkerRunner` as an explicit, separately invoked runner.
- Opt-in defaults to disabled. Disabled execution returns without calling the worker.
- Runs one bounded batch at a time; no parallel in-process batch execution.
- Poll interval and maximum batch count are bounded and validated.
- Graceful stop is checked between batches and the wait is interruptible.
- Worker exceptions propagate to the external process supervisor; they are not hidden or converted into retries.
- Added unit tests for disabled behavior, serial bounded execution, stop handling, invalid bounds, and exception propagation.

## Deliberately not enabled

This is a runner contract only. It is not imported by FastAPI startup, does not spawn a process/thread, does not register a scheduler, and is not wired to production settings. No provider adapter is enabled or called by this change.

## Operational prerequisites before a real worker process

1. Reconcile the proposed SQL with a versioned migration baseline.
2. Apply reviewed migrations only after explicit owner approval.
3. Configure and rotate a dedicated AES-256-GCM payload key in the server secret manager.
4. Configure a dedicated worker identity and service-role transport without exposing credentials.
5. Add a provider-specific idempotent adapter and verify provider status lookup semantics.
6. Implement reconciliation/collection/settlement before enabling paid generation.
7. Run disposable PostgreSQL concurrency/recovery tests and authenticated staging smoke tests.
8. Enable the runner only in a dedicated worker process with bounded replicas and monitoring.

No live Supabase, Render, provider, payment, or deployment settings were changed. No PR was merged.
