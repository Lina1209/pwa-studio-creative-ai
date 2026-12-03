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
- `backend/app/services/supabase_generation_outbox_repository.py`: service-role RPC adapter for claim, job load via injected trusted loader, fenced state transitions, acknowledgement, safe retry, unknown-outcome enqueue and pre-submit failure. It deliberately does not fetch plaintext prompts; an encrypted payload loader must be supplied.
- `backend/tests/test_supabase_generation_outbox_repository.py`: fake-RPC tests for claim mapping, strict lease counters, RPC mapping and normalized transport failures.
- `backend/tests/test_generation_outbox_worker.py`: fake-only tests for submit ordering, idempotency key use, ambiguous outcomes, safe retry classification, disabled/non-idempotent providers and empty batches.
- `backend/app/services/generation_payload_crypto.py`: AES-256-GCM payload encryption contract with authenticated binding to job, owner, provider, model and modality. Key must be supplied by server-side secret storage; the module does not generate or persist it.
- `backend/tests/test_generation_payload_crypto.py`: round-trip, identity-binding, tamper, wrong-key and malformed-payload tests.
- `backend/requirements.txt`: explicit cryptography dependency.

- `supabase/proposed/20261203_generation_outbox_worker.sql`
  - `claim_generation_outbox`: atomically claims pending events with `FOR UPDATE SKIP LOCKED`, bounded batch size and lease duration, incrementing attempt and fencing token.
  - Expired-lease reclaim is opt-in via `p_allow_expired_reclaim=true`; the default is false. It must not be enabled for a provider that lacks reliable idempotency.
  - `ack_generation_outbox`: compare-and-swap acknowledgement; stale worker/fencing-token writes are rejected; completed acknowledgement is replay-safe.
  - `retry_generation_outbox`: bounded retry delay/attempt count and explicit failure classification. Safe retries reset the job to `queued`; when the retry cap is reached after a proven pre-submit failure/provider-confirmed non-acceptance, the hold is released and the job is marked failed in the same transaction.
  - `mark_generation_outbox_unknown`: closes the submit event, marks the job `reconciliation_required`, changes the wallet hold outcome to `unknown` without releasing credits, and creates a separate `generation.reconcile` event.
  - `mark_generation_job_submitting` and `record_generation_job_submission`: require the current worker/fencing token and persist provider job identity before outbox acknowledgement.
  - `fail_generation_before_submit`: releases a still-pending hold only when provider resolution failed before any submit attempt.
  - RPC execution is service-role-only; direct table access remains revoked.
- `tests/generation_outbox_worker_pg17.py`
  - Two concurrent workers do not claim the same pending event.
  - Explicit expired-lease reclaim increments the fencing token.
  - A stale worker cannot acknowledge after reclaim.
  - Acknowledgement replay is harmless.
  - Definite retry is delayed and reaches dead-letter after the attempt cap.
  - Ambiguous provider outcome preserves the credit hold and queues reconciliation rather than another submit.
  - Submit-worker event-type filtering leaves reconciliation events pending for a separate worker.
  - Exhausted definite pre-submit retries release the held credits and mark the job failed; ambiguous outcomes never take this path.
- Workflow now applies all three proposed SQL files to a disposable PostgreSQL 17 service and runs wallet, atomic admission, and worker tests. Push path filters include all relevant SQL and test files.

## Operational invariants

1. The outbox event key must be the provider idempotency key wherever the provider supports it.
2. Do not set `p_allow_expired_reclaim=true` unless the provider adapter can safely deduplicate repeated submissions. Otherwise an expired submit lease is ambiguous and must go through reconciliation.
3. Never call retry for a timeout or uncertain provider response. Use `mark_generation_outbox_unknown`; held credits remain held until authoritative reconciliation.
4. Acknowledgement means the handler has durably recorded the submission outcome; it must not precede persistence of that outcome.
5. Worker leases/fencing protect database writes, not external provider side effects. Provider idempotency and reconciliation are still mandatory.

## Not implemented

- No running worker process/scheduler, provider-specific adapter, status polling/reconciliation worker, output collection/storage, or backend API wiring. The Supabase repository adapter covers outbox/job state RPCs but still requires a trusted encrypted job-payload loader. The proposed job table does not yet contain encrypted provider request payload fields or a service-only payload-fetch RPC; the AES-GCM crypto contract is groundwork only.
- No real customer tariff selection, live wallet, checkout, payments, refunds, chargebacks, or production pricing.
- No migration ledger reconciliation and no live Supabase changes.
- No Render deployment and no paid provider calls.

## Verification status

CI findings and fixes: workflow run 49 exposed the wallet ledger-count expectation (corrected from 6 to 8); run 53 then passed wallet lifecycle and exposed an ambiguous `job_id` reference in atomic-admission replay (qualified the outbox alias). Later PostgreSQL run 78 passed wallet lifecycle and atomic admission, then found malformed dollar quoting in the three new PL/pgSQL worker transition functions; all were corrected to `$ ... $`. The safe retry RPC now resets queued state and releases holds only after definite pre-submit retry exhaustion. The worker PG17 test was expanded to cover submit-state persistence, provider-job recording, stale worker write rejection, and pre-submit hold release. Backend run 427 caught an assertion mismatch (`()` vs `[]`) in the new repository-adapter test; the expectation was corrected. Backend run 431 is queued for the corrected unit suite. A fresh PostgreSQL 17 run (run 89) is queued against the corrected dollar-quoted SQL and the expanded worker lifecycle test. The latest backend unit run (run 441) is also queued with the corrected tuple expectation and repository adapter tests. Do not mark this slice green until both matching runs complete successfully. Treat all PostgreSQL 17 checks as pending until a matching run reports success. This checkpoint is not a production-readiness claim.
