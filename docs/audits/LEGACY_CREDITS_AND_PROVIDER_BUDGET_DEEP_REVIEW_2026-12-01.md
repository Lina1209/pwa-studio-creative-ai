# PWA Studio — legacy credits, provider cost and budget deep review

**Review date:** 2026-12-01  
**Source branch:** `integration/clean-review` (PR #2 source archive)  
**Target branch:** `audit/current-project-review-2026-12-01`  
**Status:** source review only; no migration was applied, no code was merged, no live balance or provider budget was changed, and no paid provider request was sent.

## Executive conclusion

The legacy branch contains a substantial, coherent financial foundation: an append-only customer-credit ledger, quote-backed holds, source-separated credit lots, FIFO allocation, expiry handling, provider-cost evidence, per-job USD exposure reservations, global daily/outstanding spend caps, and read-only wallet reconciliation.

The core SQL transaction model is promising and should be selectively reused rather than discarded. However, it is **not production-approved**. The largest remaining blockers are authorization/governance around privileged financial RPCs, proof of all migration/test behavior on a clean PostgreSQL 17 database, and live Supabase RLS/privilege verification. Provider spend controls are fail-closed by design, but their operator configuration and exception-resolution paths need a human-actor audit trail and explicit permission checks before any admin UI can expose them.

No confirmed arithmetic defect was found in the reviewed wallet/lot reserve-capture-release path. This is a bounded source review, not proof that every concurrency interleaving or migration replay is correct.

## 1. What is implemented in the source archive

| Area | Source | Review result |
|---|---|---|
| Aggregate wallet + append-only ledger | `0018_credit_ledger_schema.sql` | Strong foundation: non-negative balances, unique operation keys, owner-scoped reads, client write revocation, update/delete rejection trigger. |
| Grant / reserve / release | `0019_credit_hold_lifecycle.sql` | Row-locked and idempotent; reserve is owner-bound to a job and creates a hold plus ledger entry. Initially not atomic with job creation. |
| Atomic credited job + capture | `0020_atomic_credited_generation.sql` | Job, outbox event and hold are created in one transaction; successful job completion and capture are coupled. |
| Immutable pricing quote | `0021_persist_pricing_quotes.sql` | Owner/idempotency-bound quote snapshot with immutable trigger; quote contract still needs end-to-end server-side verification. |
| Provider cost evidence | `0022_generation_provider_cost_events.sql` | Append-only events, job-owner/provider/model binding, unique job-operation key, provider usage de-duplication, cumulative known-cost evidence. |
| Terminal failure / retry | `0023_release_credits_on_terminal_worker_states.sql` | Releases holds on terminal failure; retry keeps hold until terminal outcome. |
| Per-job provider cap | `0025_provider_cost_budget_admission.sql` | Requires server-authored USD cap and active worker lease; unknown cost blocks another billable operation. |
| Global provider cap | `0026_global_provider_budget_reservations.sql` | Singleton-row serialization, daily spend cap, outstanding exposure cap, durable reservation per job, unknown/orphan evidence fails closed. |
| Source-separated credit lots | `0031_credit_lots_and_allocations.sql` | Backfills old balances without minting new credits; maps held balances to legacy lots; pauses aggregate-only mutation RPCs. |
| FIFO lots / expiry / capture / release | `0032_lot_aware_credit_lifecycle.sql` | Wallet-first locking, expiry-aware FIFO allocation, allocation-level capture/release, aggregate wallet and ledger updated transactionally. |
| Entitlements / reconciliation | `0033_entitlement_policy_and_wallet_reconciliation.sql`, `0034_paginated_wallet_reconciliation.sql` | Versioned disabled-by-default policies, event idempotency, bounded expiry batch, read-only reconciliation and keyset pagination. |
| Plan quota integration | `0067_atomic_plan_credited_generation.sql` | Combines job/hold/outbox with daily/monthly plan reservations in one SQL transaction. |

## 2. Positive controls worth preserving

### Customer credits

- Wallet balances are constrained non-negative; holds are unique per job and per owner/operation key.
- Financial writes are routed through narrowly named `SECURITY DEFINER` functions with fixed `search_path = pg_catalog, public`.
- Browser roles do not receive direct wallet/hold/ledger write privileges. RLS policies scope reads by `auth.uid() = user_id`.
- Reserve, capture and release write the wallet projection and ledger in the same database transaction.
- Exact idempotent replays return the original operation; changed parameters under the same key are rejected.
- Lot-aware migration backfills legacy balances and held reservations without issuing extra credits.
- FIFO selection spends earliest-expiring lots first; expired unreserved credits are removed before new admission.
- On release, allocations from still-valid lots are restored; allocations from already-expired lots are forfeited rather than silently extending their expiry.
- Reconciliation compares wallet, lots, holds, allocations and latest ledger balances; it reports drift but does not silently repair it.

### Provider spend

- Provider usage/cost events are separate from customer credits. They do not automatically debit the user's wallet.
- Unknown provider cost is not converted to zero.
- Global budget admission locks the singleton policy row before the job and reservation rows, serializing concurrent admissions.
- One per-job exposure reservation is reused on worker reclaim rather than reserved repeatedly.
- Unknown reservations remain outstanding until explicit reconciliation; expired worker leases do not release provider exposure.
- Cost evidence is append-only and deduplicated by operation key; provider usage IDs have a separate uniqueness constraint.

### Recovery and worker

- The old worker uses one stable job-derived provider key across lease reclaims, rather than treating each worker claim as a new paid operation.
- Provider recovery treats pending/unknown/unavailable lookup as uncertainty, not as proof of absence.
- The worker records provider cost evidence before storage/completion when the adapter supplies usage data.
- If the provider supplies no usage contract, the reservation remains conservatively outstanding rather than inventing a zero cost.
- This is a generic worker contract; the provider-idempotency audit still finds no certified concrete video-provider adapter.

## 3. Findings and required gates

| Severity | Finding | Evidence / consequence | Required action |
|---|---|---|---|
| **P0 — before any real paid launch** | No clean PostgreSQL 17 replay of the complete legacy migration chain was performed in this review. | Individual SQL tests/CI results from older PR snapshots do not prove the full ordered chain, migration idempotency, grants, and all cross-migration replacements together. | Replay the exact intended migration set on disposable PostgreSQL 17 from empty state; then run every SQL migration test and verify final function definitions/privileges. |
| **P0 — before any live financial writes** | Service-role-only RPCs are a technical boundary, not a human finance authorization model. | Examples: `grant_user_credits`, `grant_user_credit_lot`, `grant_user_credit_entitlement`, `configure_provider_budget_policy`, `resolve_generation_provider_reservation`. Several accept an owner/amount/reason but do not independently prove a human operator identity. | Keep these RPCs unavailable to browser/authenticated roles. Any backend route must require the dedicated finance permission, enforce scope/expiry, derive actor from verified server auth, write immutable admin audit events, and apply dual approval for high-risk grants/budget changes/resolution. |
| **P1 — before finance/admin UI** | Global provider budget configuration and manual reservation resolution lack a complete human-actor audit contract at the SQL boundary. | `configure_provider_budget_policy` sets `updated_by = session_user`; under PostgREST this is a database connection identity, not a verified human administrator. `resolve_generation_provider_reservation` similarly relies on service-role invocation and stores `session_user` as resolver. | Pass a server-verified actor UUID and permission scope from a trusted backend boundary, validate it against finance-role registry, and write an immutable audit event with before/after policy or resolution details. Never trust a client-supplied actor field. |
| **P1 — before credit grants** | Generic grant primitives can issue arbitrary positive credits when invoked with service role. | The database validates amount bounds and idempotency but does not enforce grant reason categories, operator approval, plan entitlement, or purchased-payment evidence for every lot type. | Restrict generic adjustment grants to a dedicated audited workflow. Purchased lots must be created only from verified payment fulfillment; free/subscription/bonus lots only from approved entitlement events. |
| **P1 — before automated provider retries** | Provider-side idempotency and lookup guarantees remain adapter-specific and uncertified. | `provider_operation_recovery.py` permits same-key resubmit only after a `not_found` lookup when adapter claims idempotency. The separate audit found no production video adapter with documented endpoint-level retention/consistency evidence. | Keep paid provider adapters disabled until exact endpoint docs, key scope/retention, lookup consistency, ambiguous-timeout sandbox tests and invoice reconciliation are documented. |
| **P1 — before enabling worker** | Provider exposure reservations can remain locked indefinitely after missing usage evidence or ambiguous provider outcomes. | This is intentionally fail-closed. `unknown` reservations require operator resolution; no scheduler or automatic proof-of-no-charge exists. | Build an audited reconciliation queue and bounded operational runbook. Do not auto-release on timeout, worker lease expiry, missing usage, or a generic `not_found`. |
| **P1 — before subscription launch** | Credit-lot expiry and compensation rules are not yet a complete customer policy. | Entitlement policies are disabled by default. Credit compensation design explicitly separates internal credit adjustment from cash refunds; original-lot restoration vs adjustment-lot expiry remains a policy decision. | Approve and publish lot expiry, rollover, cancellation, partial compensation and cash-refund rules before enabling plans or purchases. |
| **P2 — before scale** | Global budget admission serializes all provider starts on one singleton policy row. | This is safe against races but can become a throughput bottleneck as concurrency grows. | Measure lock wait and admission latency under load; only then consider partitioned provider/account budgets while preserving a global hard ceiling. |
| **P2 — operational visibility** | Wallet snapshot is intentionally bounded (20 holds, 100 lots, 100 allocations, limited ledger history). | The API reports truncation and full aggregate totals; the UI must not present a bounded sample as the complete history. | Provide paginated owner history and a distinct admin reconciliation screen; clearly label truncated samples. |
| **P2 — migration hardening** | Ledger UPDATE/DELETE trigger does not intercept TRUNCATE. | Direct `TRUNCATE` is revoked from application roles, but a table owner/superuser can still bypass row triggers. | Keep table ownership restricted to migration/DB operators; monitor privileged DDL and document that append-only is an application-role guarantee, not tamper-proof storage against the database owner. |

## 4. Transaction and locking review

Observed intended lock order is broadly consistent:

1. Job row where the operation is job-scoped.
2. User wallet row.
3. Credit lot rows / hold allocation rows.
4. Hold and ledger writes within the same transaction.

The global provider-budget path locks the singleton policy row before the job and reservation rows. Provider-cost recording locks the job before inserting an event; its trigger updates the reservation. Operator reconciliation locks policy → job → reservation before appending cost evidence. This is internally consistent in the reviewed paths, but it still needs adversarial concurrent PostgreSQL tests to prove no deadlocks or double admission.

The lot lifecycle's expiry behavior is conservative: it expires only unreserved availability; reserved amounts retain their source expiry and are either consumed on capture or forfeited on release if their lot has expired. This avoids resurrecting expired subscription/free credits.

## 5. Specific items that must be tested, not assumed

1. Two concurrent reserve requests for the same user with different jobs and the same/competing idempotency keys.
2. Concurrent grant + reserve + expiry sweep for one user.
3. Capture racing with terminal failure/release and with cancellation.
4. Worker crash after provider acceptance, after cost event insert, after result checkpoint, after private upload, and after completion commit but before HTTP response.
5. Unknown cost event, known cost event, repeated exact event, changed evidence under same key, and duplicate provider usage ID.
6. Concurrent global-budget admission at exactly the daily and outstanding limits.
7. Global budget disabled, partially configured, zero/invalid, and unknown-cost cases all deny billable admission.
8. Reservation reconciliation replay, altered resolution, duplicate resolution key, and operator identity/permission checks.
9. Entitlement event replay across policy version changes; same event key with changed source/metadata; concurrent duplicate grant.
10. Lot expiry immediately before reservation, during a hold, before release, and during capture.
11. Reconciliation of wallet-only, lot-only, hold-only, allocation-only and ledger-only rows; pagination across more than one page.
12. Every function's EXECUTE privileges after the full migration chain: `anon` and `authenticated` denied for all mutation RPCs; service-role grants only where required.
13. Verify no payment path can mint purchased credits without a verified, unique, successful payment fulfillment event.
14. Run the tests on PostgreSQL 17 and then validate RLS/privileges in a disposable Supabase project; mocked PostgREST tests are not a substitute.

## 6. Reuse plan for the canonical architecture

Do not merge PR #2 wholesale and do not copy its migrations directly into the current migration directory. The PR has migration identity collisions with main and a large divergent history.

Recommended selective reuse:

1. Keep the newer generation job/outbox foundation as the canonical queue model.
2. Port the stable **one logical provider operation per job** invariant from the legacy worker, but only after the newer provider journal is corrected so worker claim attempts are not confused with billable provider operations.
3. Port the lot-aware wallet/hold/ledger model as one reviewed migration series after a clean schema reconciliation against the current main branch.
4. Preserve the global provider budget reservation model, but add the audited finance actor/permission layer before any configuration or resolution endpoint is exposed.
5. Preserve read-only reconciliation; add admin reporting and alerting without auto-repair.
6. Keep payment fulfillment and purchased-credit grants separate: only a verified payment fulfillment event may create a purchased lot.
7. Implement credit compensation as a separate, explicitly approved workflow. Never describe a credit adjustment as a cash refund.

## 7. Source evidence reviewed

- `supabase/migrations/0018_credit_ledger_schema.sql` — blob `85c57f76b7f9bb51c75383d5b18727a061fedacd`
- `supabase/migrations/0019_credit_hold_lifecycle.sql` — blob `a9cc412f23a186db65a103d85f16c7006080a3c2`
- `supabase/migrations/0020_atomic_credited_generation.sql` — blob `50f07a5554b2fade7ce2959dd941c5167cdfe9cb`
- `supabase/migrations/0022_generation_provider_cost_events.sql` — blob `0cebfc8a3d4adf93384f92dd4de6b011115a9c6b`
- `supabase/migrations/0023_release_credits_on_terminal_worker_states.sql` — blob `af5b9c27180e9adbd31590ce10c01118f0364b54`
- `supabase/migrations/0025_provider_cost_budget_admission.sql` — blob `082b2d58c82d13b1ff33a475ece134b94fa34088`
- `supabase/migrations/0026_global_provider_budget_reservations.sql` — blob `b38cd894410647187867f73dbfd1880c1987c496`
- `supabase/migrations/0031_credit_lots_and_allocations.sql` — blob `3488b02c4d31c99977b64206962f3e2c3ed3bcd5`
- `supabase/migrations/0032_lot_aware_credit_lifecycle.sql` — blob `b0ce8f95d175a0dd7e777a48d13d88b5ec327f23`
- `supabase/migrations/0033_entitlement_policy_and_wallet_reconciliation.sql` — reviewed from PR #2 source branch.
- `supabase/migrations/0034_paginated_wallet_reconciliation.sql` — blob `9fd41bc2540894ae65efe56b89ff3b010072aaf7`
- `supabase/migrations/0067_atomic_plan_credited_generation.sql` — reviewed from PR #2 source branch.
- `backend/app/services/credit_wallet_service.py` — reviewed owner-scoped read-only snapshot parser.
- `backend/app/services/generation_worker.py` and `backend/app/services/provider_operation_recovery.py` — reviewed retry/recovery flow.
- `docs/CREDIT_COMPENSATION_DESIGN.md` — design-only; no cash refund capability.
- `docs/PROVIDER_IDEMPOTENCY_AUDIT_2026-11-23.md` — billable provider adapter remains uncertified.

**Validation status:** no local SQL replay, no live Supabase roundtrip, no live provider request, and no new CI run were performed for this review. This report is a source-code audit and a prioritized test plan, not a go-live approval.
