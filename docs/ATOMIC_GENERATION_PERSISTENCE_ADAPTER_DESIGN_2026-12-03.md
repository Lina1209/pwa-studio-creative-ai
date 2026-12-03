# Atomic Generation Persistence Adapter — Design and Safety Boundary

Date: 2026-12-03  
Status: design only; not a migration and not approved for production execution.  
Target branch: `integration/canonical-studio-assembly`.

## Purpose

Define the persistence boundary needed to turn the existing pure-Python atomic generation admission contract into a durable, race-safe workflow. This document deliberately does not modify the live Supabase project, add a migration to the active migration chain, enable billing, or submit work to an AI provider.

Related contracts:
- `backend/app/services/atomic_generation_admission.py`
- `backend/app/services/generation_admission_contract.py`
- `backend/app/services/customer_tariff_wallet_bridge.py`
- `backend/app/services/generation_job_lifecycle.py`
- `backend/app/services/outbox_worker_contract.py`

## Current implementation boundary

The Python contracts validate the shape and replay semantics of an admission bundle, but they do not persist it or provide database transaction isolation. The live application still has no durable generation-job repository, customer wallet repository, transactional outbox worker, or provider reconciliation worker. The proposed wallet SQL in `supabase/proposed/` is a draft only and has not been applied.

The canonical Supabase migration ledger was not found during the read-only audit. Therefore, no new SQL file should be promoted into `supabase/migrations/` or replayed until the baseline and deployment history are reconciled.

## Required atomic transaction

The production adapter must implement one database transaction for admission. The transaction must perform these operations in this order:

1. Validate the authenticated owner identity and operation authorization in the trusted backend.
2. Resolve the idempotency record using the scoped key: owner, operation, and client request ID.
3. If a matching completed admission exists, compare the canonical request fingerprint, tariff ID/version/digest, quote ID, requested units, and expected job/outbox identity. Return the exact prior result only when every immutable field matches. Reject key reuse with changed content.
4. Lock the wallet account row with `SELECT ... FOR UPDATE`. All wallet mutation paths must use the same account-first lock order.
5. Re-check available balance and the quote's immutable pricing snapshot while holding the lock.
6. Insert the immutable credit hold and corresponding ledger event; update the account's available/held aggregates in the same transaction.
7. Insert the generation job in `queued` state, binding owner, operation, request fingerprint, quote snapshot, provider/model selection, and immutable pricing metadata.
8. Insert exactly one outbox event for the job with `pending` state and a stable event ID.
9. Persist the idempotency result and commit.

Any failure before commit must roll back all writes. A committed transaction must never leave a wallet hold without its matching job and outbox event, or a queued job without its matching hold and outbox event.

No provider API call, file upload, email, webhook, or other network operation may occur inside this transaction.

## Idempotency and uniqueness

The database must enforce uniqueness, not rely only on application checks. Proposed unique scopes:

- Wallet account: one account per owner and currency.
- Admission idempotency: owner + operation + request ID.
- Hold: one hold per generation job; hold ID is stable across retries.
- Generation job: stable job ID and scoped idempotency identity.
- Outbox: one admission event per job; event ID unique.
- Ledger: immutable event ID unique; source reference unique for each credit/hold/capture/release event.

Use a canonical SHA-256 request fingerprint and a separate digest for the full tariff policy snapshot. Do not use a mutable tariff row as the historical source of truth. Store the exact snapshot/version/digest used by the quote.

A replay with the same key and same complete immutable payload returns the existing admission. A replay with changed payload, units, quote, tariff digest, hold amount, job ID, or event ID must fail closed with a conflict. It must not create a second hold or silently adopt new pricing.

## Locking and balance invariants

Use one global lock order for every wallet mutation:
1. wallet account row;
2. hold row(s), sorted by stable ID;
3. ledger/idempotency rows as required.

Never acquire a hold row first and then its account row. This reduces deadlock risk across concurrent reservations and settlement.

The database transaction must enforce:
- available, held, and spent balances are never negative;
- a hold amount is positive and currency is fixed;
- reserve moves available to held exactly once;
- capture moves the captured amount from held to spent and returns unused held credits to available;
- proven no-charge release moves the entire held amount back to available;
- unknown provider outcome leaves the hold in held state until reconciliation;
- every aggregate balance change has an immutable ledger event;
- ledger rows are append-only for application roles.

Do not automatically refund on timeout, connection loss, or an ambiguous provider response. Those outcomes are `unknown_outcome` and require provider-specific reconciliation.

## Outbox and worker contract

The admission transaction only writes a pending outbox event. A separate worker claims it after commit using a short lease and a monotonically increasing fencing token.

Worker requirements:
- Claim with a database transaction and `FOR UPDATE SKIP LOCKED` (or an equivalent atomic claim).
- Persist lease owner, lease expiry, and fencing token.
- Submit to the provider only after the claim transaction commits.
- Before writing a result, verify that the worker still owns the current fencing token.
- A stale worker must not overwrite a newer attempt.
- Retry only when the provider contract proves that retry is safe.
- Preserve provider request IDs and idempotency identifiers when supported.
- Mark ambiguous submissions `unknown_outcome`; do not blindly resubmit.
- Dead-letter exhausted deterministic failures with a reason code and trace metadata.
- Keep provider response payloads and secrets out of public client responses.

The worker must be restart-safe. A lease expiry permits another worker to reconcile or continue only after checking provider status or a provider-supported idempotency mechanism.

## Settlement and reconciliation

Settlement is a separate idempotent transaction:
- On verified success, capture actual usage against the immutable quote/hold policy and release unused credits.
- On verified no-charge failure, release the hold.
- On ambiguous outcome, keep credits held and enqueue a reconciliation event.
- On provider-confirmed refund or reversal, record a distinct compensating ledger event; never rewrite prior ledger entries.

Customer-facing status must distinguish queued, running, succeeded, failed, and delayed/reconciliation-required states without exposing internal provider secrets or raw exception data.

## Security and RLS boundary

The browser must never write wallet balances, holds, ledger rows, generation state, outbox rows, provider request IDs, or settlement fields directly.

Preferred initial boundary:
- All wallet and admission mutations execute through a trusted backend/service-role path.
- No direct authenticated grants on wallet ledger, holds, idempotency, or outbox tables.
- If any read endpoint is introduced, expose only owner-scoped safe projections through a narrowly scoped backend route or reviewed RLS policy.
- SECURITY DEFINER functions, if eventually used, must pin `search_path`, validate caller/service role explicitly, avoid dynamic SQL, and have EXECUTE revoked from PUBLIC/anon/authenticated unless explicitly required.
- Webhook signatures must be verified in the trusted backend before any credit event is accepted.
- Never store payment-card data or provider secrets in these tables.

The existing private `studio-exports` storage boundary must remain server-only. This design does not alter storage policies.

## Failure and concurrency test matrix

Before a production adapter can be considered:
1. Same-key/same-payload concurrent requests produce one job, one hold, one outbox event, and one reservation.
2. Same-key/changed-payload requests conflict without balance movement.
3. Different keys racing for insufficient balance admit only the requests whose total holds fit.
4. Injected failure after each write step rolls back all rows and aggregates.
5. Duplicate ledger source event is rejected without double-applying balance.
6. Capture, release, and settlement replay do not double-move balances.
7. Unknown provider outcome preserves the hold and creates reconciliation work.
8. Expired lease plus stale worker cannot overwrite a newer fencing token.
9. Worker crash before provider submission is recoverable.
10. Worker crash after provider submission but before result persistence resolves via provider status/idempotency, not blind resubmission.
11. Dead-letter transition preserves diagnostic metadata without leaking secrets.
12. Owner isolation and service-only mutation grants are verified with separate database roles.

Tests must run against a disposable PostgreSQL 17 fixture and include independent concurrent database connections. Synthetic tests are not proof that the live Supabase schema or migration history is ready.

## Rollout gates

Do not implement or enable the production adapter until all gates pass:

- Reconcile the canonical Supabase migration baseline and live schema.
- Review the proposed wallet schema and every constraint/index/RLS/grant.
- Confirm owner identity mapping and production JWT signing compatibility.
- Add repository-level transaction tests and worker fencing tests.
- Add provider-specific idempotency/status/reconciliation adapters.
- Verify price snapshots and owner-approved tariff policy; no invented provider rates or margins.
- Add operational monitoring, alerting, manual reconciliation and audit trail.
- Obtain explicit owner approval for any live schema change, provider spend, paid generation, payment integration, or production deployment.

## Explicit non-actions

This document does not:
- modify Supabase or its migration ledger;
- change RLS, grants, storage, Auth, or project settings;
- read or change Render secrets or environment values;
- deploy either Render service;
- call AI providers or consume credits;
- activate customer charging, checkout, subscriptions, refunds, or paid generation;
- merge PR #88 or change `main`.

