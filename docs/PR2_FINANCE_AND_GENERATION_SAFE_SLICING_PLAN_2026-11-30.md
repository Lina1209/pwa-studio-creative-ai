# PR #2: safe decomposition plan for generation, credits and payments
Date: 2026-11-30

## Decision

Do not merge PR #2 as one unit. It is a 273-file / 98-migration change set with broad overlap against the current application and an unresolved GitHub mergeability state (`dirty`). Keep it as a reviewed source pool. Extract small, dependency-ordered slices onto a fresh branch from current `main`, with one PR per capability boundary.

This is a source review plan only. It does not authorize or perform production migrations, deployment, provider spend, payment activation, or changes to secrets.

## Verified PR facts

- PR #2 is open and draft, base `main`, head `integration/clean-review`, head SHA `5fed507113b953574bab7e2d53c39dacc8791c4c`.
- It reports 273 changed files, 98 SQL migration files (0002 and 0005–0098, with some numbering gaps), and 719 commits in its PR metadata.
- GitHub currently reports `mergeable=false`; the PR description says `dirty`.
- The PR description records successful historical CI on earlier integration heads, including 5fed507, but a fresh run/status lookup for that exact head previously returned no runs/statuses. Treat historical CI claims as historical, not as proof of current merge readiness.
- The current production database audit did not find the generation-job, outbox, wallet, hold, ledger, quote, payment-order tables or corresponding public RPCs. The production migration ledger was also not found. Therefore none of these migrations may be assumed applied.
- Current live database has `public.projects` with UUID `id` and `owner_id`, but each migration's preconditions and schema assumptions still require isolated verification.

## Recommended extraction sequence

### Slice 0 — prerequisite and migration baseline (no production write)
**Purpose:** establish a reproducible baseline before any feature migration is proposed.

Review and test:
- `supabase/migrations/0002_storage_and_moderation.sql`
- `supabase/migrations/0005_cloud_projects_and_storage.sql`
- `supabase/migrations/0006_assistant_conversation_updated_at.sql`
- `supabase/migrations/0007_enforce_project_owner_integrity.sql`
- `supabase/migrations/0008_enforce_child_owner_integrity.sql`
- Existing main-branch schema and all currently deployed migrations, reconciled manually because the expected migration ledger was not found.

Gate:
- Build a disposable PostgreSQL 17 database from a documented baseline.
- Confirm the migration history against live schema without replaying migrations against production.
- Resolve duplicate/overlapping migration numbering and any drift before adding new migration IDs.
- Verify extensions, auth schema assumptions, project ownership constraints, Storage buckets and policies.
- Do not run a candidate migration against production as a discovery technique.

### Slice 1 — durable generation job + transactional outbox (no credits)
**Purpose:** establish the single canonical asynchronous job contract before wiring generators.

Core SQL:
- `0009_generation_jobs_and_outbox.sql` — job/outbox tables, indexes, RLS, service-role-only writes. Explicitly requires `public.projects`, UUID project/owner columns and PostgreSQL 15+.
- `0010_create_generation_job_rpc.sql` — atomic idempotent job + outbox creation.
- `0011_link_generation_jobs_to_movie_scenes.sql`
- `0012_create_scene_generation_job_rpc.sql`
- `0013_generation_job_worker_lifecycle.sql`
- `0014_outbox_delivery_lifecycle.sql`
- `0015_generation_job_terminal_failure.sql`
- `0016_harden_generation_job_idempotency.sql`

Backend:
- `backend/app/services/generation_jobs.py`
- `backend/app/services/supabase_generation_worker_repository.py`
- `backend/app/services/generation_worker_runner.py`
- `backend/app/services/generation_worker_runtime.py`
- `backend/app/services/worker_repository_errors.py`

Tests:
- `backend/tests/test_generation_jobs_service.py`
- `backend/tests/test_supabase_generation_worker_repository.py`
- `backend/tests/test_generation_worker_runner.py`
- `backend/tests/test_generation_worker_runtime.py`
- `supabase/tests/generation_jobs_migration_test.sql`

Acceptance:
- Same user + same idempotency key + same request returns the original job; changed request conflicts.
- Job and outbox event are atomic.
- Claim/heartbeat/retry/terminal transitions are fenced by worker lease.
- Project ownership is enforced in the database.
- Browser cannot mutate job or outbox state directly.
- Disposable PostgreSQL 17 tests cover concurrent duplicate submissions, simultaneous claims, lease expiry and replay.
- No generator UI is switched on in this slice.

### Slice 2 — provider operation journal and recovery (still no live provider)
**Purpose:** make ambiguous provider submissions recoverable before allowing any external spend.

Core SQL:
- `0017_generation_provider_operation_journal.sql`
- `0024_generation_result_sha256.sql`
- Review cancellation/recovery migrations `0085_generation_job_cancellation_requests.sql`, `0086_generation_worker_cancellation_handshake.sql`, `0087_generation_cancellation_backend_bridge.sql` only after the base worker lifecycle is stable.

Backend:
- `backend/app/services/provider_operation_recovery.py`
- relevant journal/recovery methods in `backend/app/services/generation_worker.py`
- `backend/app/services/generation_result_storage.py`
- `backend/app/services/generation_storage_recovery.py`

Acceptance:
- Persist provider operation intent before network submission.
- Never blindly resubmit an operation whose outcome is unknown.
- Provider idempotency key and operation journal survive worker restart.
- Result bytes are validated, hashed and stored privately; only opaque asset/job identifiers reach the browser.
- Test provider timeout after remote acceptance, worker crash, duplicate callback, corrupt output and storage failure.
- Keep provider registry empty or test-only until the separate provider adapter review.

### Slice 3 — signed pricing quote and credit ledger foundations
**Purpose:** establish authoritative customer price and immutable accounting before any billable job.

Core SQL, in order:
- `0018_credit_ledger_schema.sql`
- `0019_credit_hold_lifecycle.sql`
- `0020_atomic_credited_generation.sql`
- `0021_persist_pricing_quotes.sql`
- `0023_release_credits_on_terminal_worker_states.sql`
- Then review the later ledger evolution as a separate, explicit migration tranche: `0030_credit_wallet_snapshot.sql`, `0031_credit_lots_and_allocations.sql`, `0032_lot_aware_credit_lifecycle.sql`, `0033_entitlement_policy_and_wallet_reconciliation.sql`, `0034_paginated_wallet_reconciliation.sql`.

Backend:
- `backend/app/services/pricing_service.py`
- `backend/app/services/credit_wallet_service.py`
- `backend/app/services/admin_credit_ledger.py`
- `backend/app/services/initial_entitlement.py`

Tests:
- `backend/tests/test_pricing_service.py`
- `backend/tests/test_pricing_quote_endpoint.py`
- `backend/tests/test_credit_wallet_service.py`
- `backend/tests/test_credit_wallet_api.py`
- `backend/tests/test_admin_credit_ledger.py`
- relevant migration tests and concurrency tests.

Acceptance:
- Price and model come only from server-owned configuration; browser-supplied price is ignored.
- Quote is owner-bound, request-bound, expiring, signed and immutable.
- Atomic admission creates one job, one outbox event and one credit hold/ledger reservation.
- Replays cannot reserve twice; changed request under the same idempotency key conflicts.
- Terminal success settles exactly once; failure/cancel/expiry releases exactly once.
- Ledger is append-only; wallet projections reconcile to ledger/holds/lots.
- Unknown or unconfigured price fails closed. Keep the pricing catalog empty and paid generation disabled until approval.

### Slice 4 — provider cost and budget admission
**Purpose:** prevent unbounded provider spend and reconcile estimates with actual cost.

Core SQL:
- `0022_generation_provider_cost_events.sql`
- `0025_provider_cost_budget_admission.sql`
- `0026_global_provider_budget_reservations.sql`
- Review later AI admission/budget migrations `0029_ai_request_admission.sql`, `0047_movie_ai_endpoint_admission.sql`, `0048_align_ai_admission_rpc_endpoints.sql`, `0049_ai_daily_admission_limits.sql`, `0050_sync_ai_provider_cost_reservations.sql`, `0051_admin_ai_budget_controls.sql`, `0059_ai_monthly_admission_limits.sql`, `0088_ai_provider_cost_request_modality.sql`, `0089_vision_ai_admission_endpoint.sql` as distinct endpoint-specific changes.

Backend:
- `backend/app/services/ai_admission.py`
- `backend/app/services/ai_cost_admission.py`
- `backend/app/services/admin_ai_cost_budget_controls.py`
- `backend/app/services/admin_ai_cost_budget_reporting.py`
- `backend/app/services/admin_ai_usage_reporting.py`

Acceptance:
- Reserve global/provider budget before provider call.
- Actual provider usage/cost is journaled separately from estimate.
- Budget reservation, release and reconciliation are idempotent.
- Per-user, per-endpoint, per-day/month and global ceilings fail closed.
- Alerts and admin reporting are read-only until separately authorized controls are reviewed.
- No secrets or provider credentials enter browser code or logs.

### Slice 5 — plan entitlements and quotas (after credit admission)
**Purpose:** add free/subscription limits without changing the core ledger contract.

Core SQL:
- `0033_entitlement_policy_and_wallet_reconciliation.sql` (shared ledger dependency)
- `0056_pricing_catalog_drafts.sql`, `0057_plan_catalog_drafts.sql`, `0058_seed_inactive_free_entitlement.sql`
- `0060_plan_approval_and_assignment_foundation.sql` through `0069_enforce_generation_job_and_video_plan_limits.sql`

Backend:
- `backend/app/services/entitlements.py`
- `backend/app/services/plan_quotas.py`
- `backend/app/services/plan_drafts.py`
- `backend/app/services/plan_operations.py`

Acceptance:
- Draft catalog is inactive by default.
- Plan assignment and quota reservation are atomic with job admission.
- Daily/monthly windows, concurrency and reset semantics are deterministic and tested.
- No plan is purchasable or assigned to real users until approved and activated explicitly.

### Slice 6 — payment foundation (separate, last, dormant)
**Purpose:** prepare payment records without enabling checkout or granting credits.

Core SQL:
- `0052_payment_order_foundation.sql`
- `0053_payment_order_rpcs.sql`
- `0072_payment_fulfillment_outbox.sql` through `0079_payment_provider_event_replay_hardening.sql`

Backend:
- `backend/app/services/payment_orders.py`
- `backend/app/services/payment_provider_contracts.py`
- `backend/app/services/payment_fulfillment_worker.py`

Acceptance:
- Verified raw webhook signature is mandatory; browser redirect is never proof of payment.
- Provider event/order/fulfillment idempotency and replay protection are tested.
- Credit grant is atomic, exactly once, and tied to immutable approved purchase snapshot.
- Provider adapter, webhook route, merchant credentials, checkout UI and real money remain disabled until a dedicated explicit launch approval.
- No payment provider is configured as a side effect of merging code.

## Cross-cutting files: do not bundle into the first slice

These are broad application/UI/admin changes and should be reviewed separately after the backend contract stabilizes:
- `app.js`, `index.html`, `styles.css`, `movie-storage.js`, `analytics.js`, `sw.js`
- direct messaging, profiles, support inbox, admin financial reporting, plan/catalog operations, privacy governance and site analytics.
- Each UI/API feature must have its own auth, owner-scope, rate-limit, privacy and rollback review.

## Conflicts and integration warnings

1. PR #2's generation worker uses its own `generation_jobs` and outbox contract. The separate generator candidate branch uses a different `generation_jobs` shape and synchronous provider execution. Do not combine both contracts; standardize on the PR #2 durable job/outbox model after review.
2. PR #2 private image storage and the current PR #57 Media Library use different storage integration contracts. Adapt the worker to ingest validated bytes into the existing private `studio-media` flow and create only schema-compatible `media_assets` rows; do not expose signed URLs to the browser.
3. PR #2 has 98 SQL migration files and some later migrations evolve earlier wallet/worker/payment contracts. Do not cherry-pick a later migration alone; preserve its full dependency chain and test the complete ordered chain from the verified baseline.
4. Current main already contains auth, moderation, projects, media, notifications, profiles and messaging code. Review overlapping frontend/backend files individually; avoid copying whole-tree snapshots from PR #2.
5. A successful migration test on an empty database is insufficient. Require both clean install and upgrade-from-current-main paths, PostgreSQL 17, RLS/grant checks, concurrent RPC tests, rollback/restore rehearsal and exact-head CI.

## Immediate next action

Prepare Slice 0 and Slice 1 as a small backend-only candidate branch from the latest `main`. First produce a machine-readable migration inventory and a diff-based overlap report against main; then cherry-pick only the necessary source files and migrations, run PostgreSQL 17 CI on the exact candidate SHA, and leave it as a draft PR. Do not merge, deploy, or apply migrations to production.
