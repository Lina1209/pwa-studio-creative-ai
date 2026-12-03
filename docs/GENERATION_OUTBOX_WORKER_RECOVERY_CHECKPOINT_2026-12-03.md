# Generation outbox worker and recovery checkpoint — 2026-12-03

## Scope

This is a proposed, provider-independent persistence layer for the customer generation pipeline. The SQL is under `supabase/proposed/` and is executed only by the disposable PostgreSQL 17 CI fixture. It is **not** a Supabase migration and has not been applied to any live project.

## Added

- `supabase/proposed/20261203_generation_outbox_worker.sql`
  - `claim_generation_outbox`: atomically claims pending events with `FOR UPDATE SKIP LOCKED`, bounded batch size and lease duration, incrementing attempt and fencing token.
  - Expired-lease reclaim is opt-in via `p_allow_expired_reclaim=true`; the default is false. It must not be enabled for a provider that lacks reliable idempotency.
  - `ack_generation_outbox`: compare-and-swap acknowledgement; stale worker/fencing-token writes are rejected; completed acknowledgement is replay-safe.
  - `retry_generation_outbox`: bounded retry delay/attempt count and explicit failure classification. Call only for a proven pre-submit transient failure or provider-confirmed non-acceptance.
  - `mark_generation_outbox_unknown`: closes the submit event, marks the job `reconciliation_required`, changes the wallet hold outcome to `unknown` without releasing credits, and creates a separate `generation.reconcile` event.
  - RPC execution is service-role-only; direct table access remains revoked.
- `tests/generation_outbox_worker_pg17.py`
  - Two concurrent workers do not claim the same pending event.
  - Explicit expired-lease reclaim increments the fencing token.
  - A stale worker cannot acknowledge after reclaim.
  - Acknowledgement replay is harmless.
  - Definite retry is delayed and reaches dead-letter after the attempt cap.
  - Ambiguous provider outcome preserves the credit hold and queues reconciliation rather than another submit.
- Workflow now applies all three proposed SQL files to a disposable PostgreSQL 17 service and runs wallet, atomic admission, and worker tests. Push path filters include all relevant SQL and test files.

## Operational invariants

1. The outbox event key must be the provider idempotency key wherever the provider supports it.
2. Do not set `p_allow_expired_reclaim=true` unless the provider adapter can safely deduplicate repeated submissions. Otherwise an expired submit lease is ambiguous and must go through reconciliation.
3. Never call retry for a timeout or uncertain provider response. Use `mark_generation_outbox_unknown`; held credits remain held until authoritative reconciliation.
4. Acknowledgement means the handler has durably recorded the submission outcome; it must not precede persistence of that outcome.
5. Worker leases/fencing protect database writes, not external provider side effects. Provider idempotency and reconciliation are still mandatory.

## Not implemented

- No real worker process, scheduler, queue consumer, provider adapter, provider submission, status polling, reconciliation adapter, or backend API wiring.
- No real customer tariff selection, live wallet, checkout, payments, refunds, chargebacks, or production pricing.
- No migration ledger reconciliation and no live Supabase changes.
- No Render deployment and no paid provider calls.

## Verification status

An earlier run (workflow run 24) failed in the pre-existing wallet lifecycle test before reaching atomic-admission or worker tests: its expected available-credit total was arithmetically incorrect. The expected value was corrected from 100 to 90; the wallet, atomic-admission, and worker test stages still require a fresh matching CI run. No successful run has yet been observed for the latest commit. Treat all PostgreSQL 17 checks as pending until a matching run reports success. This checkpoint is not a production-readiness claim.
