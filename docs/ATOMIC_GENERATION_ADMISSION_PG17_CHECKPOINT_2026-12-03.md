# Atomic Generation Admission — PostgreSQL 17 Checkpoint

Date: 2026-12-03  
Status: proposed SQL and disposable-database tests added; CI run pending at checkpoint creation.  
Branch: `integration/canonical-studio-assembly`.

## What was added

- `supabase/proposed/20261203_atomic_generation_admission.sql`
  - Adds a tariff snapshot digest and generation-job reference to wallet holds.
  - Adds a durable `customer_generation_jobs` table.
  - Adds a durable `generation_outbox` table with lease owner, expiry, attempt count and fencing token fields.
  - Adds service-role-only `admit_generation_atomically(...)`.
- `tests/atomic_generation_admission_pg17.py`
  - Verifies a successful admission creates one queued job, one hold, one ledger event and one pending outbox event.
  - Verifies exact replay returns the original IDs without another reservation.
  - Verifies changed request data conflicts.
  - Verifies insufficient balance creates no bundle.
  - Forces a late unique-key failure at outbox insertion and verifies the earlier wallet/job/hold/ledger changes roll back.
- `.github/workflows/customer-wallet-pg17.yml`
  - Applies both proposed SQL files only to the disposable PostgreSQL 17 service.
  - Runs wallet lifecycle tests and atomic admission tests.

## Transaction guarantees in the draft

The RPC performs the account-row lock first, then checks idempotency, updates the held/available balance, inserts the queued job, inserts the immutable hold and ledger event, and finally inserts the pending outbox event. PostgreSQL function invocation is one transaction: any raised error rolls back the entire statement, including prior writes.

Provider submission is deliberately absent. A separate worker still needs a production-grade claim/lease/fencing implementation and provider-specific idempotency/status reconciliation.

## Known boundaries and review items

- This is proposed SQL, not a production migration.
- The wallet's older standalone reserve RPC remains for the earlier isolated wallet fixture; the new atomic admission RPC is the intended path for generation requests once the repository adapter is implemented.
- The outbox schema contains lease/fencing columns, but no claim/ack/retry worker RPC is implemented yet.
- Provider budget is an immutable estimate in micro-USD; it is not a customer price and does not establish provider rates or customer tariff policy.
- The backend must derive `p_owner_id` from a verified access token and call the service-role RPC. The browser must never invoke it directly.
- The proposed migration baseline is still unresolved. Do not move this file into `supabase/migrations/` or apply it to the live Supabase project before migration reconciliation and explicit owner approval.

## Safety

No live Supabase schema, grants, RLS, storage, Auth, Render settings, secrets, deployments, provider credits, or payments were changed. PR #88 remains unmerged.
