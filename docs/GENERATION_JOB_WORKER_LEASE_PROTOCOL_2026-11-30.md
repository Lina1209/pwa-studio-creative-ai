# Generation job worker lease protocol

Status: proposal/design gate only. No live worker, generation API, provider call, credit movement, or production schema change is enabled.

## Why this is separate from outbox leases

0013 protects delivery of an outbox event to a downstream consumer. 0014 protects execution of the durable generation job itself. The two tokens and lifecycles are intentionally independent.

## Protocol

- Claim 1–20 due jobs using `FOR UPDATE SKIP LOCKED`; lease duration 30–1800 seconds.
- Every claim creates a fresh UUID fencing token and increments attempt_count.
- A running job cannot be claimed by another worker until its lease expires.
- Heartbeats extend only the current unexpired token.
- Expired leases are recovered on the next claim: retry_wait if attempts remain, otherwise terminal failed.
- Completion and failure require the current unexpired token. Old workers cannot complete, fail, or extend a reclaimed job.
- Retryable failures enter retry_wait with a bounded 1 second–6 hour delay; non-retryable failures become terminal failed.
- Eight attempts maximum by default; schema caps max_attempts at eight.
- All RPCs are service_role-only; no browser direct writes or client-supplied owner identity.

## Important limits

- The worker must still be idempotent at the provider boundary. A process may call a provider successfully and crash before recording success; a lease alone cannot prevent duplicate external work.
- No provider idempotency key, result ingestion, output validation, media_assets persistence, credit reservation/settlement, cancellation protocol, quota/rate limiting, moderation, or worker deployment is included.
- A heartbeat must happen well before expiry. If it fails, the worker must stop treating itself as owner and must not commit results.
- Job request_snapshot is returned only to service_role workers; keep it out of logs and user-facing responses.

## Validation

Disposable PostgreSQL 17 tests cover competing claims, heartbeat, expiry/reclaim, stale-token fencing, completion, retryable and terminal failure, and bounded batch size. A fresh CI success is required before considering the proposal further.

## Safety

SQL remains in `supabase/proposals/`, not `supabase/migrations/`. Never apply it to the live project as-is. Do not merge or deploy this proposal without a separate review and explicit approval.
