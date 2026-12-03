# Generation outbox worker and recovery checkpoint — 2026-12-03

## Scope

This is a proposed, provider-independent persistence layer for the customer generation pipeline. The SQL is under `supabase/proposed/` and is executed only by the disposable PostgreSQL 17 CI fixture. It is **not** a Supabase migration and has not been applied to any live project.

## Added

- `backend/app/services/generation_outbox_worker.py`
  - Injected worker orchestration for bounded `generation.submit` batches.
  - Explicit provider registry/adapter resolution; disabled or non-idempotent models fail before provider submission.
  - Persists `submitting` before the provider call, uses the durable event key as provider idempotency key, records provider job identity before acknowledgement.
  - Only a dedicated `ProviderNotSubmittedRetryable` exception can trigger retry. Generic adapter errors and ambiguous outcomes are routed to reconciliation.
  - A provider acceptance followed by an unconfirmed persistence/acknowledgement write is routed to reconciliation rather than blindly resubmitted.
  - Reconciliation events are excluded from this submit worker; they require a separate status-lookup and settlement worker.
- `backend/app/services/provider_adapter.py`: added explicit `ProviderNotSubmittedRetryable` classification.
- `backend/tests/test_generation_outbox_worker.py`: fake-only tests for submit ordering, idempotency key use, ambiguous outcomes, safe retry classification, disabled/non-idempotent providers and empty batches.
- `backend/app/services/generation_payload_crypto.py`: AES-256-GCM payload encryption contract with authenticated binding to job, owner, provider, model and modality. Key must be supplied by server-side secret storage; the module does not generate or persist it.
- `backend/tests/test_generation_payload_crypto.py`: round-trip, identity-binding, tamper, wrong-key and malformed-payload tests.
- `backend/requirements.txt`: explicit cryptography dependency.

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

- No running worker process/scheduler, concrete Supabase repository adapter, provider-specific adapter, status polling, reconciliation worker, output collection/storage, or backend API wiring. The proposed job table also does not yet contain encrypted provider request payload fields or a service-only payload-fetch RPC; the crypto contract is groundwork only.
- No real customer tariff selection, live wallet, checkout, payments, refunds, chargebacks, or production pricing.
- No migration ledger reconciliation and no live Supabase changes.
- No Render deployment and no paid provider calls.

## Verification status

An earlier run (workflow run 49) applied both proposed SQL files successfully but failed in the wallet lifecycle test's ledger-row count before reaching atomic-admission or worker tests. The expected count was corrected from 6 to 8 because each reserve/capture/release transition creates its own immutable ledger event. The next matching PostgreSQL 17 run must verify wallet, atomic-admission, and worker tests together. No successful run has yet been observed for the latest commit. Treat all PostgreSQL 17 checks as pending until a matching run reports success. This checkpoint is not a production-readiness claim.
