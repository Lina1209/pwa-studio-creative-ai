# Pixel Work: Supabase and PR #2 reconciliation

**Status:** read-only audit; documentation only.  
**Target project:** `kpfhliahuhdwskldilrl` (PWA Studio Cr AI, eu-central-1, PostgreSQL 17).  
**Candidate source:** PR #2, branch `integration/clean-review`, head `5fed507113b953574bab7e2d53c39dacc8791c4c`.  
**Audit outcome:** do not apply PR #2 migrations as a batch and do not merge PR #2 as an integration shortcut.

## 1. What was inspected

The intended Supabase project was selected explicitly by project ref and linked account. The mirror project was not queried for schema and no writes were issued.

Read-only inspection covered:
- project status and PostgreSQL version;
- public tables, columns, primary/foreign keys, row counts, and RLS-enabled flags;
- public RLS policies;
- relevant public functions;
- migration metadata exposed by the Supabase connector;
- PR #2 migration filenames and selected SQL migrations from `integration/clean-review`.

No SQL DDL/DML, migration application, provider call, balance change, secret change, deployment, or merge was performed.

## 2. Live database findings

The live project is active and healthy on PostgreSQL 17. The current public schema contains the existing PWA Studio tables, including:
- `projects`, `scenes`, `media_assets`, `characters`, `voice_profiles`;
- `profiles`, `user_profiles`, `studio_prompts`;
- `assistant_conversations`, `assistant_messages`, `ai_usage`;
- moderation, notification, direct-message, and audit tables.

RLS is enabled on all listed public application tables.

The live schema currently does **not** contain the key durable generation/finance objects inspected in PR #2:
- `generation_jobs`, `outbox_events`;
- `credit_wallets`, `credit_holds`, `credit_ledger`, `credit_lots`, `credit_hold_allocations`;
- `generation_pricing_quotes`, `generation_provider_cost_events`;
- `provider_budget_policy`, `generation_provider_cost_reservations`;
- `ai_request_admission_windows`, `ai_request_admission_reservations`;
- `ai_provider_budget_policy`, `ai_provider_daily_budgets`, `ai_provider_cost_reservations`.

No matching public RPCs for generation-job lifecycle, credit lifecycle, provider-budget admission, or AI request admission were found.

`ai_usage` exists and contains telemetry records, but it is not a wallet, credit ledger, durable queue, or atomic provider-cost reservation system.

### Migration-history caveat

The Supabase connector's migration listing returned an empty list, and `supabase_migrations.schema_migrations` is not present in the inspected database. Therefore this audit cannot use a canonical applied-migration ledger to prove which historical migration files were applied. The live schema inventory is the current evidence; migration history must be reconciled from repository/backup/deployment records before any DDL is considered.

## 3. Important compatibility finding

PR #2 is not a drop-in migration chain for the current live schema.

Migration `0009_generation_jobs_and_outbox.sql` expects `public.projects` with UUID `id` and `owner_id`; the live project has those columns, so this particular prerequisite appears compatible.

However, migration `0011_link_generation_jobs_to_movie_scenes.sql` explicitly requires:
- `public.studio_projects`;
- `public.studio_scenes`;
- `public.studio_media`;
- `public.generation_jobs`.

The live schema instead exposes `public.projects`, `public.scenes`, and `public.media_assets`. This is a direct naming/schema mismatch. The later scene-bound job RPC in `0012` also uses `studio_scenes`. Do not run 0011/0012 against the current database unchanged. First design and test an explicit compatibility mapping or a carefully reviewed migration aligned to the actual live tables. Do not create parallel duplicate studio tables just to satisfy the old chain.

## 4. Reusable architecture from PR #2

The following patterns are valuable and should be preserved after adapting names and contracts to the live schema:

1. **Durable task + transactional outbox** (`0009` onward): one authoritative task record, idempotency key, immutable request/pricing snapshots, and an outbox event committed in the same transaction.
2. **Worker lease lifecycle** (`0013` onward): claim, lease, heartbeat, retry, terminal states, and server-only RPC permissions. The SQL foundation does not itself deploy a worker.
3. **Provider-operation journal** (`0017`): track accepted/unknown/failed provider submissions so ambiguous timeouts do not trigger unsafe duplicate spend.
4. **Append-only customer credit ledger and holds** (`0018`-`0020`): atomic reserve at admission and capture/release tied to verified job completion/failure.
5. **Immutable quote snapshots** (`0021`): owner-bound idempotency and short-lived signed quote evidence.
6. **Actual provider-cost evidence** (`0022`): keep provider costs distinct from customer credit debits.
7. **Fail-closed provider spend admission** (`0025`-`0026`): known server-authored ceiling, global exposure limits, reservations, and no billable call when cost evidence is unknown.
8. **Distributed request admission** (`0029`): atomic per-user request limits rather than relying only on a process-local semaphore.
9. **Source-separated customer credit lots** (`0031`-`0032`): useful for distinguishing free, subscription, purchased, bonus, and legacy credits with auditable allocation.

These are candidate patterns, not evidence that they are deployed or safe to apply without adaptation.

## 5. Critical isolation warning: migration 0050

`0050_sync_ai_provider_cost_reservations.sql` is for synchronous DeepSeek/Gemini requests, not Pixel Work accounting. Its initial inserts set the global AI provider budget to enabled with a USD 2.00 daily cap and USD 0.50 outstanding reservation cap, and seed USD 1.00 daily budgets for DeepSeek and Gemini.

Applying it blindly could change the operational admission limits for existing synchronous AI traffic, including Kati's path. Do not include this migration in a Pixel-only rollout without a separate impact review, approved limits, and tests. Pixel must have a separate budget namespace and must never debit Kati's budget or customer generation credits.

Likewise, `0026` is a global generation-provider exposure control, not automatically Pixel's internal Work budget. A dedicated Pixel budget/account namespace must be explicit in the data model and authorization boundary.

## 6. PR #2 integration risk

PR #2 currently changes 273 files and includes 95 migration files in its changed-file set. Its GitHub status is open, draft, and reported unmergeable due to conflicts. It is not a safe unit to merge or deploy as-is.

Do not cherry-pick the whole finance chain or resolve conflicts by simply choosing one side. Reconcile individual migration prerequisites, existing live table names, RPC grants, RLS policies, and the backend call sites first.

## 7. Recommended next implementation sequence

### Stage A — schema alignment (no production writes)
- Build a mapping of each PR #2 prerequisite to the actual live table/column/constraint.
- Resolve the `studio_*` versus current `projects/scenes/media_assets` mismatch.
- Review all relevant migrations in order, including prerequisite migrations not changed by PR #2.
- Establish a trustworthy migration baseline from repository history, backup, or deployment records because the live migration registry is absent.

### Stage B — isolated test database
- Create an isolated disposable PostgreSQL 17 test database matching the live schema baseline.
- Apply only the adapted, minimal migration sequence there.
- Test owner isolation, RLS, service-role-only RPC grants, idempotency, concurrent admission, rollback, cancellation, unknown provider outcomes, and ledger immutability.
- Verify Kati and existing `/api/chat` behavior remain unchanged.

### Stage C — Pixel Work accounting design
- Define a distinct internal account namespace for `pixel_work`, separate from customer credit wallets and synchronous Kati/AI provider reservations.
- Use integer USD micros for internal budget accounting; keep provider-reported cost evidence separately recorded.
- Require atomic budget reservation + durable task admission + audit record before any future execution.
- No task worker or provider call until a separate implementation and approval stage.

### Stage D — explicit future approval
Only after test evidence and a reviewed migration diff should production DDL, provider spend, worker deployment, or any financial setting be proposed for separate approval.

## 8. Current decision

**Safe to proceed:** documentation, schema mapping, isolated test design, and no-cost policy tests.

**Not approved / not performed:** applying migrations to the live Supabase project, enabling payment or customer-credit flows, funding Pixel, enabling provider spend, changing Kati, deploying a worker, merging PR #2, or deploying to Render.
