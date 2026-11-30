# Credit reservation and double-charge protection audit — 2026-11-30

**Status: read-only source audit. No wallet, credit, payment, migration, provider or production setting was changed.**

## Executive decision

PWA Studio already has a substantial candidate credit and generation lifecycle in PR #2 (`integration/clean-review`). Do not create another wallet, quote table, hold mechanism or ledger. The generator feature branch must be adapted to this one canonical lifecycle rather than introducing a second billing path.

However, this candidate finance foundation is not live in the selected production Supabase project and is not ready to activate. Treat it as a design/code candidate only.

## What PR #2 already provides in source

1. **Server-owned signed quotes.** The pricing service binds a short-lived HMAC-signed quote to the verified owner, exact provider/model/job type, canonical request hash, idempotency key, quantity, maximum authorized customer charge, catalog version and expiry. The production catalog is empty by default; unknown prices fail closed.
2. **Persistent quote replay.** `generation_pricing_quotes` plus `store_generation_pricing_quote` persist the first quote for an owner/idempotency key. A matching retry returns the original snapshot; changed request identity/quantity is rejected.
3. **Atomic admission.** `create_credited_generation_job_with_outbox` creates the generation job, outbox event, credit hold, wallet reservation and reserve-ledger entry in one database transaction. A duplicate key returns the original job/hold only if the immutable request and quote match. Insufficient credits abort the transaction.
4. **Idempotent settlement.** `complete_credited_generation_job` captures the held credits and marks the job succeeded in one transaction. Exact completion replay does not debit a second time; a different result path is rejected.
5. **Terminal release rules.** Worker failure/retry/lease-expiry logic releases a held reservation only when the job becomes terminal. A retry retains the hold. This avoids releasing credits while a provider operation may still complete.
6. **Separate provider-cost accounting.** Provider USD cost events and provider-budget reservations are separate from customer credit balances. Estimates/unknown cost are not silently treated as an invoice.
7. **Plan quota integration.** A plan-aware credited admission RPC exists in the candidate branch to combine credit holds with applicable quota reservations.

## Double-charge protections and remaining caveats

- The database uniqueness/idempotency path is the actual concurrency guard; a browser disabled button or a frontend confirmation dialog is not sufficient.
- The same idempotency key must be reused for a network retry of the same user action. A genuinely new generation needs a fresh key and a newly issued quote.
- The quote must be issued and verified server-side. The browser must never supply the credit amount, model price, provider-cost ceiling or trusted owner ID.
- Admission must commit before any provider call. If the database admission result is ambiguous due to a timeout, the server must look up/replay the same idempotency key; it must not create a new key and submit another provider operation.
- Provider timeouts after submission are ambiguous outcomes. Do not release the hold or resubmit blindly until the durable provider-operation journal/lookup has reconciled whether the provider accepted or completed the operation.
- The worker must verify result bytes, MIME/signature, size, owner path and private Storage persistence before calling the atomic capture RPC.
- A successful database capture is not proof of provider invoice accuracy. Provider actual cost must be reconciled separately.
- Manual grants, adjustments, refunds and plan changes need their separate authorization and audit workflow; they must not be exposed as ordinary creator endpoints.

## Production reconciliation result

The read-only inspection documented in PR #55 reports PostgreSQL 17.12 but no live `generation_jobs`, `outbox_events`, `credit_wallets`, `credit_holds`, `credit_ledger`, `generation_pricing_quotes`, payment-order tables or matching public RPCs in the selected production project. The migration ledger `supabase_migrations.schema_migrations` was also absent at inspection time.

Therefore the wallet and atomic reservation code described above is **not currently a live user balance or live charging feature**. No real credits should be shown as spendable and no paid generation should be enabled based on the candidate branch alone.

## CI and review status observed

- PR #2 is open and draft, with 273 changed files; GitHub reported it as not mergeable at the time of the source audit.
- PR #2 head: `5fed507113b953574bab7e2d53c39dacc8791c4c`.
- The current workflow lookup returned no PR-triggered workflow runs and the combined status endpoint returned no status checks for that exact head. No passing-CI claim is made for PR #2.
- PR #55 documents the generator/finance mismatch and proposes adapting generator providers to the PR #2 durable worker rather than calling providers synchronously.

## Required next steps before any paid generation

1. Establish a trustworthy migration baseline from the live schema and Supabase migration metadata; the missing history table means filenames alone cannot prove what ran.
2. Build a disposable PostgreSQL 17 database from a sanitized dump of the exact live schema and replay a cleaned, ordered migration chain there. Resolve duplicate migration prefixes and all schema collisions first.
3. Split PR #2 into small reviewable slices; do not merge the 273-file PR wholesale. Re-run CI on the exact candidate commits and add upgrade tests from the live baseline, not only an empty database.
4. Integrate one modality (image first) with the canonical signed quote → persisted quote → atomic job/outbox/hold → durable worker → private asset verification → atomic settlement flow.
5. Add real concurrent-session tests for same-key duplicate requests, changed-request key reuse, insufficient balance rollback, quote expiry, worker lease expiry, provider timeout, retry, cancellation, terminal release and exact completion replay.
6. Keep the pricing catalog empty, worker/provider flags off, and payment/checkout disabled until actual provider costs, storage/egress, payment fees, FX/tax, refunds and support costs have been reviewed and the owner explicitly approves the commercial model.
7. Do not migrate or deploy to production without a separate explicit approval after staging evidence is complete.

## Safety boundary

This document is an audit artifact only. It does not add a wallet API, change credit balances, create quotes, call providers, apply SQL, change Render/Supabase settings, merge a PR or deploy anything.