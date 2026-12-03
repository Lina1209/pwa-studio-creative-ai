# Generation settlement transaction checkpoint — 2026-12-03

## What was added

- `supabase/proposed/20261203_generation_settlement.sql`
  - Proposed-only `generation_settlements` immutable record and service-role-only `settle_generation_job(...)` RPC.
  - Locks wallet account, generation job and hold in the established order.
  - Verifies provider job identity and terminal status against the persisted job.
  - Rejects estimated usage and non-terminal/unknown provider outcomes.
  - Successful completion requires an owner-scoped existing `media_assets` record, output SHA-256, immutable tariff digest and actual customer-credit amount.
  - Captures actual credits and returns unused held credits; only provider-confirmed failed/cancelled zero-billable-usage outcomes release the hold.
  - Changes job state to succeeded/failed in the same database transaction as settlement.
  - Exact immutable replay returns `already_settled`; changed replay returns conflict.
  - A previously unknown hold can be resolved only after matching terminal provider evidence has been checked.
- `tests/generation_settlement_pg17.py` exercises success, replay, changed replay, failure release, unknown-hold resolution, estimated-usage rejection and missing-output rejection.
- The disposable PG17 workflow now applies this proposed SQL after worker contracts and runs the settlement test.
- The synthetic fixture includes a minimal owner-scoped media-assets table.

## Safety boundary

This is a proposed SQL contract and synthetic test only. It has not been applied to the canonical Supabase project. No live wallet, media metadata, generation job, RLS, grants, Storage, provider, payment, Render or production state was changed. No provider credits were spent. PR #88 remains draft and unmerged.

## Verification status

The GitHub connector confirms the new commits are on `integration/canonical-studio-assembly`. At checkpoint time no workflow run was returned for the latest commit, so the new settlement SQL and test are **not yet CI-verified**. A successful disposable PostgreSQL 17 run will still not establish production schema compatibility or provider/payment readiness.

## Remaining implementation gates

1. Obtain a green CI run for the exact branch head and inspect all SQL/test steps.
2. Add the service-role settlement repository adapter and focused unit tests.
3. Reconcile the proposed schema against the live migration baseline without applying changes.
4. Implement provider terminal-evidence collection and durable media output persistence adapter.
5. Add reconciliation worker and alerting for ambiguous provider outcomes.
6. Only after explicit approval, prepare an isolated staging migration and end-to-end validation plan.
