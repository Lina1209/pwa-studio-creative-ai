# Pixel Work: live-schema mapping and isolated durable-admission proposal

**Status:** design proposal only; no SQL or runtime implementation.  
**Parent evidence:** `docs/PIXEL_WORK_SUPABASE_RECONCILIATION.md`.  
**Target:** intended PWA Studio Cr AI project, PostgreSQL 17.  
**Decision:** Pixel Work should use a separate internal task/accounting subsystem for its first milestone. It should not reuse customer-facing `generation_jobs` or customer credit wallets.

## 1. Why a separate subsystem is the safer fit

Pixel Work is an internal research, repository, documentation, and later controlled engineering agent. It is not a user media-generation job. Its lifecycle, permissions, cost attribution, and cancellation rules differ from customer generation:

- Pixel tasks are initiated by an authenticated studio owner, not by a customer buying image/video/audio generation.
- Pixel operating budget must not consume customer credits, Kati's synchronous AI budget, or a user's subscription allowance.
- Pixel's initial allowed work is read-only planning/research; later repository writes require a separately approved capability.
- A Pixel task may have no PWA Studio project, scene, character, or media asset attached.

Reusing `generation_jobs` would couple an internal agent to a customer generation workflow and invite accidental cross-account charging, RLS inheritance, worker routing, and provider-budget interactions. A polymorphic `generation_jobs` extension is not justified for this first milestone.

## 2. Mapping to the live schema

| Concern | Live evidence | Pixel proposal |
|---|---|---|
| Authenticated principal | Supabase Auth JWT; backend verifies JWT/JWKS | Derive `owner_id` only from verified JWT claims. Never accept it from request JSON. |
| Existing studio projects | `public.projects` (not `studio_projects`) | No mandatory FK. Optional `context_project_id` may reference `public.projects(id)` only after verifying the live column type and owner policy in the migration baseline. |
| Existing scenes/media | `public.scenes`, `public.media_assets` (not `studio_scenes` / `studio_media`) | No mandatory FK and no writes to these tables in Pixel admission. References, if later needed, must be typed and ownership-checked. |
| Existing AI telemetry | `public.ai_usage` | Optional best-effort telemetry only. Not a wallet, task queue, reservation, or accounting source of truth. |
| Existing customer finance | No inspected customer wallet/ledger/hold tables currently present | Do not create a Pixel balance by repurposing customer credits. Keep future customer finance as a separate project-wide design. |
| Existing synchronous provider controls | PR #2 migration 0050 would affect DeepSeek/Gemini synchronous AI path | Pixel must not write to or silently inherit these controls. Define a separate Pixel policy and explicit provider allowlist. |

The live schema inventory is current evidence, not a complete historical migration baseline. Before SQL is authored, confirm the exact types, constraints, indexes, grants, and RLS policies from a reproducible PostgreSQL 17 baseline. Do not infer that similarly named tables are interchangeable.

## 3. Proposed minimal logical data model

Names below are proposals, not approved migrations.

### 3.1 `pixel_work_tasks`

One durable record per admitted Pixel task.

Suggested fields:
- `id uuid primary key`;
- `owner_id uuid not null` — derived by the server from verified auth;
- `agent_key text not null check (agent_key = 'pixel_work')`;
- `task_kind text not null` — strict server-side allowlist (for example `repo_audit`, `documentation`, `web_research`, `file_analysis`, `test_plan`);
- `status text not null` — initially only `admitted`, `cancelled_before_start`, `rejected`, `reconciliation_required`;
- `idempotency_key text not null`;
- `request_fingerprint text not null`;
- `request_snapshot jsonb not null` — bounded, validated, secret-redacted server-authored snapshot;
- `policy_version text not null`;
- `budget_reservation_id uuid not null`;
- `created_at`, `updated_at`, and optional `cancelled_at`.

Constraints:
- unique idempotency scope on `(owner_id, agent_key, idempotency_key)`;
- task ownership immutable after admission;
- agent identity is server-owned, not caller-selectable;
- no generic arbitrary tool name or executable shell/code field;
- no FK to `generation_jobs`, customer wallets, scenes, or media assets.

### 3.2 `pixel_work_outbox`

Transactional handoff record created in the same transaction as task admission and budget reservation.

Suggested fields: UUID, task FK, event type, immutable payload snapshot, creation time, delivery state, attempt count, and deduplication key. In the first milestone it remains **unconsumed**: no worker, poller, queue, Redis, Celery, or provider execution is introduced.

### 3.3 Internal Pixel budget

Use a distinct internal namespace, with no FK or shared balance against customer wallets:

- `pixel_work_budget_accounts`: owner, fixed agent key, currency `USD`, policy status, and accounting metadata.
- `pixel_work_budget_ledger`: append-only signed integer amounts in USD micros, event type, idempotency key, task/reservation reference, and immutable audit metadata.
- `pixel_work_budget_reservations`: one reservation per admitted task, integer amount in USD micros, state, and idempotency key.
- `pixel_work_provider_cost_events`: append-only provider-reported actual cost evidence, provider/model, external request identifier where available, currency, amount in integer micros, and reconciliation status.

Accounting rules:
- 1 USD = 1,000,000 micros; never use floating-point values for money.
- A reservation is not a charge; actual provider cost is not the same as the internal budget debit.
- Ledger entries are append-only; corrections use compensating entries, never mutation/deletion.
- Unknown prices or missing conservative cost ceilings fail closed before admission.
- Do not seed, fund, or set any balance in this design document.
- Do not share the customer credit ledger even if its engineering patterns are reused.

For the first no-execution milestone, the budget account can be configured with zero available budget and all billable/provider-executing task kinds denied. A later funding amount and provider limits require separate explicit approval.

## 4. Atomic admission contract

A future server-only RPC/service transaction must perform all admission checks and writes atomically:

1. Validate the Supabase JWT in the backend and derive `owner_id` from its verified subject.
2. Select the fixed `pixel_work` agent identity and server-side task/tool allowlist.
3. Validate request size, task kind, policy version, idempotency key, and canonical request fingerprint.
4. Resolve a server-authored price/cost ceiling. If unknown, reject.
5. Lock the Pixel budget account row and check enabled state, available amount, per-task cap, daily cap, and any outstanding reservation cap.
6. On idempotent replay, return the existing task only when the fingerprint matches; reject key reuse with a different request.
7. Insert the budget reservation, append the ledger reservation entry, insert the task, and insert its outbox event in one database transaction.
8. Commit all records together or none of them.

The RPC must not accept caller-supplied `owner_id`, `agent_key`, price, cost, provider, account id, or budget amount as authoritative values.

## 5. Permissions and isolation

- Enable RLS on all Pixel tables.
- Owner reads are scoped to the authenticated owner; do not grant clients direct INSERT/UPDATE/DELETE on accounting tables.
- Mutating admission/cancellation functions are backend/service-role only, with narrowly scoped grants.
- The backend must still enforce ownership; service-role access bypasses RLS and is not itself an authorization decision.
- No public client may read internal provider-cost evidence, internal budget policy, or operational task payloads.
- Do not expose secrets, provider keys, raw authorization headers, or sensitive tool outputs in task snapshots or logs.
- Kati's `/api/chat`, system prompt, telemetry behavior, and provider-budget controls remain unchanged.

## 6. State and ambiguous outcomes

Initial admission states are intentionally narrow:
- `admitted`: durable and reserved, but not executing;
- `cancelled_before_start`: cancellation confirmed before any worker claim;
- `rejected`: admission denied without reservation;
- `reconciliation_required`: an invariant or accounting discrepancy requires operator review.

Do not add a generic `failed` terminal state until worker/provider semantics are specified. Once execution is introduced, a provider timeout after a request may have been accepted is ambiguous: do not automatically retry or release the reservation until the provider operation is reconciled.

The first milestone has no claim/heartbeat/worker lifecycle. Those capabilities require a separate design, threat review, and approval.

## 7. Migration strategy

Do not port PR #2 migrations 0009–0050 wholesale. Do not create compatibility `studio_*` tables. Do not apply migration 0050 as part of Pixel work.

Before writing a migration:
1. Reconstruct the actual applied migration baseline from repository history, backups, and deployment records.
2. Build a disposable PostgreSQL 17 fixture matching the live schema, including auth roles, RLS, grants, and relevant existing objects.
3. Decide whether Pixel tables live in `public` with strict RLS or a dedicated non-exposed schema; verify Supabase API exposure and function search paths.
4. Validate UUID types, FK targets, ownership policies, and role grants against the actual baseline.
5. Test concurrent admission, idempotent replay, fingerprint mismatch, zero budget, daily/task caps, transaction rollback, cancellation races, ledger immutability, and secret redaction.
6. Confirm no query or write path touches customer credit tables, `ai_provider_cost_reservations`, `ai_usage` as accounting, or Kati's chat route.

## 8. Acceptance criteria before implementation

- [ ] Separate Pixel budget namespace; no customer wallet reuse.
- [ ] No dependency on `generation_jobs` or old `studio_*` table names.
- [ ] Owner identity comes only from verified JWT.
- [ ] Atomic task + reservation + ledger + outbox admission.
- [ ] Idempotency and fingerprint mismatch are deterministic.
- [ ] Integer USD micros only.
- [ ] RLS and service-role grants are tested, including negative cross-owner tests.
- [ ] Zero-budget and unknown-cost requests fail closed.
- [ ] No worker, provider call, external spend, funding, or production database mutation in this milestone.
- [ ] Kati's existing behavior and budgets remain unchanged.

## 9. Explicit non-goals

This proposal does not implement API routes, SQL migrations, workers, queue consumers, provider adapters, GitHub writes, shell/code execution, payments, balance funding, production configuration, deployment, or merge. It is a schema decision record to guide a later isolated implementation and test plan.
