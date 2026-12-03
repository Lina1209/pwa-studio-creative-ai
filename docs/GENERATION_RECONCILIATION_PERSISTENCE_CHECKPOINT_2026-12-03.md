# Generation reconciliation persistence checkpoint — 2026-12-03

## Proposed database contract

- Adds a service-only observation table containing provider job ID, normalized status, and observation time. Raw provider payloads are not stored.
- Adds a lease/fencing-protected RPC to record a provider status observation. It verifies the event is a reconciliation event and that the provider job ID matches the immutable saved job identity. Each observation is uniquely bound to its outbox ID and fencing token, making exact replays idempotent.
- Adds a separate fenced retry RPC for accepted/running and unknown observations.
- Terminal status is recorded and the reconciliation event can be acknowledged, but this layer does not collect output, settle usage, capture wallet credits, release holds, or refund payments.
- Authenticated/anon/public direct table access is revoked; RPC execution is service_role-only.
- Adds a disposable PostgreSQL 17 test covering event isolation, provider identity binding, stale fencing rejection, retry, terminal acknowledgement, and preservation of the unknown wallet hold.

## Safety boundary

The SQL is proposed only and is not a live Supabase migration. It must be reviewed against the unresolved migration baseline before any production application. The provider observation is normalized metadata only; no prompts, generated media, raw provider responses, or credentials are persisted here.

## Remaining work

Implement a concrete service-role repository adapter for the reconciliation RPCs, extend PG17 coverage to unknown/running and terminal branches with concurrency, then design output collection and usage settlement as separate idempotent stages. No provider adapter or worker process is enabled by this checkpoint.
