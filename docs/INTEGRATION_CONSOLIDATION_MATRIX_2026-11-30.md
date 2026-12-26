# Integration Consolidation Matrix — 2026-11-30

Status: read-only repository review plus this documentation artifact. No PR merged, no production change, no database migration, no secret or Render setting changed.

## Executive decision

Use **PR #2 (`integration/clean-review`) as the provisional integration candidate**, not as a release-ready branch. It is the cleanest documented single-history candidate and carries the broad backend/security/generation/finance foundation. It is not yet validated on its exact current head: the GitHub commit-status lookup returned no status entries and the PR-triggered workflow lookup returned no runs for head `11abb23ae53fcd70c3e039d43c7e213453125b58`.

Do not merge PR #1 or PR #4 wholesale. PR #1 is a very large 1,037-commit / 162-file review branch with no current-head CI evidence returned; PR #4 is a separate 441-commit / 130-file implementation line with extensive overlapping backend/frontend and SQL work. Treat PR #4 as a source of selectively portable fixes and tests after comparison against PR #2, not as a second foundation.

PR #3 is a **dependent finance-audit extension** based on PR #2's exact integration head. Its current head has a successful workflow run (run 3360, conclusion success). Preserve that dependency; do not retarget it to main or merge it independently of its base.

PR #9 is the shared Supabase secret-key header helper. PR #10 is based on PR #9 and its latest recorded backend-unit workflow succeeded (run 21). It is a provider-spend admission layer, not a replacement for the shared customer credit wallet or the full finance ledger. Before integrating, compare its RPC reservation path against PR #2's existing provider-cost reservation/admission code and choose one canonical reservation writer to avoid double-reserving the same provider call.

## Candidate matrix

| PR | Current branch / base | Current head | Evidence returned | Decision |
|---|---|---|---|---|
| #1 | `audit/full-project-review` → main | `b7676dc00251be4ee249fb381d52d7e169549b46` | 1,037 commits, 162 files; no status entries or PR-triggered runs returned for this head | Do not merge wholesale. Use only targeted audited patches/tests. |
| #2 | `integration/clean-review` → main | `11abb23ae53fcd70c3e039d43c7e213453125b58` | 717 commits, 273 files; source branch reportedly passed earlier, but no current-head status or PR-triggered run returned | Provisional canonical integration candidate; fresh CI on this exact SHA is a hard gate. |
| #3 | `audit/finance-integrity-foundation` → PR #2 branch | `82e44319d57051f2bee6d784c6b29f4793670add` | Workflow run 3360 completed successfully; draft; 15 files; migrations 0099–0103 | Keep stacked on #2. Re-run after any base/head change. Read-only audit only; not production accounting activation. |
| #4 | `fix/supabase-key-compat-2026-11-23` → main | `b72a240134e36e9b09aaa5f1594127ee918c61ae` | 441 commits, 130 files; no status entries or PR-triggered runs returned for this head | Do not merge wholesale. Selectively compare Supabase header compatibility, credit, privacy, UI and tests with #2. |
| #9 | `fix/supabase-secret-key-headers-2026-11-29` → main | `51a72cd89b8a44113ba94fe19d610e087f3ea68d` | 9 commits, 8 files; PR description says automated test execution pending | Review and test the common Supabase header helper; do not assume verified live Supabase compatibility. |
| #10 | `feat/atomic-ai-budget-admission-2026-11-29` → PR #9 branch | `53ff9687f83904647895fddf72ac9aa1ac85dd48` | Backend unit workflow run 21 completed successfully; SQL not run against live project | Keep dependent on #9. Reconcile with #2 provider-cost reservations before adoption; do not create a second charge/reservation path. |

Related generation line (not a candidate to merge as one block):
- PR #24 `feature/unified-generation-foundation` is an earlier generation foundation branch from main. Its own description explicitly says provider generation is not connected and no real image is produced yet.
- PR #26 `feature/studio-generators-foundation` is stacked on PR #25 and describes Gemini image/video/music/speech adapters. Provider tests are mocked and no real paid provider call or real Storage roundtrip was performed. Its migration range 0015–0017 must be compared with the selected integration branch before any port.
- PR #17 storage-write lockdown is stacked on PR #16. It is a security gate, not an independent standalone migration; verify live Storage policies and upload dependencies before rollout.
- PR #48 remains the owner-office/audit documentation branch. This matrix is documentation only.

## Confirmed migration namespace collision

PR #2 and PR #4 cannot be combined by copying their migration directories as-is.

PR #2 contains the generation/finance migration line beginning with:
- `0009_generation_jobs_and_outbox.sql`
- `0010_create_generation_job_rpc.sql`
- `0011_link_generation_jobs_to_movie_scenes.sql`
- subsequent numbered generation, wallet, budget, finance, payment, privacy, messaging and creator-profile migrations through `0098_direct_message_edit_delete.sql`.

PR #4 contains a different migration line using the same version namespace:
- `0010_direct_message_notifications.sql`
- `0011_atomic_message_rate_limit.sql`
- `0012_atomic_ai_rate_limit.sql`
- `0013_unified_credit_wallet.sql`
- `0014_admin_analytics_summary.sql`
- `0015_credit_provider_outcome_resolution.sql`
- `0016_credit_grant_source_allowlist.sql`
- `0017_preserve_credit_history_on_user_delete.sql`
- `0018_durable_ai_usage_outbox.sql`
- `0019_assistant_history_trusted_writes.sql`.

These are distinct SQL files with overlapping version identifiers. This is a **hard stop for combined migration rollout**. Do not rename or reorder migrations that may already have been applied. Do not apply either branch's migration folder to the live project by guesswork. First obtain the exact target Supabase project identity and inspect its migration ledger/schema read-only; then construct a forward-only reconciliation manifest with unique new versions for genuinely new work and explicit handling for already-applied SQL. The live migration history was not inspected in this pass.

PR #3's 0099–0103 range is numerically later than PR #2's 0098 endpoint and is based on PR #2, so it is structurally consistent only if the selected canonical base is exactly the reviewed #2 lineage and all earlier migrations are reconciled. It is not proof that those migrations are safe to apply to production.

PR #10 uses a timestamped migration (`20261129000300_ai_budget_admission.sql`) to avoid a simple numeric-prefix collision, but timestamping alone does not prove dependency or schema compatibility.

## CI evidence — exact heads checked

- PR #1: no combined status entries; no PR-triggered workflow runs returned.
- PR #2: no combined status entries; no PR-triggered workflow runs returned. The earlier source-branch run mentioned in its description is not a substitute for a run on the exact clean integration head.
- PR #3: workflow run 3360 completed successfully on the inspected head.
- PR #4: no combined status entries; no PR-triggered workflow runs returned.
- PR #9: no current-head run evidence was returned in the metadata reviewed; PR description says tests were not yet automatically executed.
- PR #10: backend unit workflow run 21 completed successfully on the inspected head.

A missing status/run response is recorded as **no evidence returned**, not as proof that CI never ran. Re-run required workflows against exact selected SHAs after integration/rebase. For #2 this is the first blocking action.

## Canonical responsibility map (provisional)

| Domain | Canonical owner candidate | Must not duplicate |
|---|---|---|
| Authentication and Supabase REST headers | One shared helper from reviewed #9/#4 work, selected after exact code comparison | Per-service ad hoc header construction |
| Customer credits / lots / holds / settlement | PR #2 wallet and generation lifecycle, reconciled with #4's alternative wallet implementation | A second wallet, ledger, or credit deduction writer |
| Provider AI budget admission | One provider-exposure reservation path selected between #2 and #10 | Double reservation for one provider request |
| Durable generation jobs | PR #2 job/outbox/worker lineage as baseline | Parallel job tables/workers from #24/#26 without explicit modality integration |
| Payment order / fulfillment | PR #2 payment foundation; PR #3 read-only reconciliation extension | Separate competing order/fulfillment state machines |
| Finance integrity audit | PR #3 read-only snapshot RPCs, stacked on #2 | Dashboard totals that cannot trace to canonical source rows |
| Creative UI and privacy controls | Selectively port tested PR #4 changes into the canonical tree | Wholesale replacement of the integration frontend |
| Image/video/music/speech provider adapters | PR #26 as an adapter proposal, only after provider/API, quote, job, storage, safety and real staging tests | Treating mocked adapters as production-ready generators |
| Private media Storage writes | Reviewed server-mediated storage design plus PR #17 gate | Browser-side service-role access or bypass of quota checks |
| Owner Operations Office | PR #48 specification | Any owner UI before backend owner-only authorization and step-up verification |

## Ordered safe integration plan

1. Freeze production and schema changes. Confirm the exact PWA Studio Supabase project before any schema inspection.
2. Re-run CI on exact PR #2 head. Inspect workflow definitions and logs; add missing disposable-Postgres tests if the workflow is incomplete.
3. Review PR #2 migration tree end-to-end and produce a numbered manifest including main's historical duplicate 0005 issue. Confirm no duplicate versions and explicit dependency order within the branch.
4. Compare PR #4 against PR #2 by responsibility and exact files. Port only fixes that are demonstrably absent and non-conflicting; create a fresh isolated PR for each coherent set.
5. Review PR #9 helper and run unit tests; integrate one helper only after checking all Supabase REST call sites.
6. Reconcile PR #10 with PR #2's provider budget reservation and generation cost ledger. Select one idempotent reservation/settlement writer; test known, unknown and ambiguous outcomes in disposable PostgreSQL.
7. Keep PR #3 stacked on the chosen #2 lineage and rerun all tests after any rebase.
8. Only then review PR #24/#26 adapters against the canonical job/credit/storage architecture. Require real isolated staging provider and Storage tests before calling any modality ready.
9. Verify PR #17's Storage policy effect and upload dependencies before proposing any migration.
10. Produce a release candidate with two-account RLS/Storage tests, cross-modality smoke tests, finance reconciliation, mobile/offline tests, rollback plan and owner approval.

## Explicitly not done

No branch was merged or force-updated. No PR was closed. No SQL was applied. No production or staging secrets were read or changed. No Render settings or deployment were changed. No provider request, payment, refund, credit deduction, upload deletion, or media cleanup was performed.


## Follow-up verification — exact PR #2 base drift and test scope (2026-11-30)

A second comparison against the repository's current refs changes the integration decision:

- PR #2's base SHA is `6bb6eb91152ff14045e4d82d928cf073dfe0ad97`, which is also the merge base returned by GitHub for `main...integration/clean-review`. Current comparison: **diverged, 717 commits ahead and 162 commits behind**. GitHub currently reports `mergeable=false`.
- PR #4 current comparison against `main`: **diverged, 441 commits ahead and 89 commits behind**; merge base `bd316a43203e9967c5ebc7a8ee0e959c42a28884`.
- Comparing PR #4 against the PR #2 integration head returns **diverged, 514 commits ahead and 717 behind**. It is not a child branch of the PR #2 candidate and cannot be safely integrated by a simple merge.
- No PR-triggered workflow runs were returned for PR #2's exact current head `11abb23ae53fcd70c3e039d43c7e213453125b58`. This is missing evidence, not proof that no other workflow was ever run.

### Revised integration decision

PR #2 remains the strongest *source candidate* by scope and test architecture, but it is **not currently merge-ready and must not be described as a clean merge candidate against today's main**. Its head is behind main and GitHub reports merge conflicts/unresolved mergeability. Do not update/rebase the branch in place yet. First create a separate integration-reconciliation branch from current main, then port/replay the reviewed PR #2 tree in controlled slices and resolve conflicts with tests. Preserve PR #2 as an immutable reference until that review is complete. PR #4 should remain a separate source of targeted changes only.

### What PR #2's CI actually tests

The `quality.yml` workflow defines:
1. JavaScript syntax, Python compile, backend pytest, manifest JSON validation.
2. Disposable PostgreSQL migration/integration tests.

The PostgreSQL job uses a purpose-built test harness, not a blanket apply of every migration file. The generation test harness creates minimal `auth` and `storage` schemas and explicitly includes selected migrations: 0005, 0007, 0009–0030, then 0050, 0088 and 0046, with later focused SQL tests including payment fulfillment and other domains. This is useful targeted coverage, but does **not** prove every migration from 0001 through 0098 is applied in order in a pristine Supabase-compatible database. The harness also uses minimal mock schemas and roles; it is not a substitute for a full Supabase stack and real RLS/Storage acceptance tests.

Required additions before release:
- a generated migration manifest checking unique version prefixes and explicit dependency order;
- a disposable full-chain test applying every migration in canonical order to a Supabase-compatible PostgreSQL baseline;
- explicit test for both original main 0005 files and the intended forward-only reconciliation;
- test that every migration referenced by a workflow exists and every migration intended for release is covered by at least one test;
- rerun backend and SQL workflows on the new reconciliation branch's exact head;
- verify two-account RLS/Storage boundaries separately.

### Immediate safe next actions

1. Keep PR #2 and #4 untouched as historical review sources.
2. Create a new branch from current main for reconciliation, not by force-updating either existing branch.
3. Port one domain at a time: Supabase headers/auth, core security, generation jobs, customer wallet, provider budget, payment fulfillment, privacy/messaging, UI.
4. For every domain, record source PR/file, target file, conflict resolution, tests, and migration dependencies.
5. Keep PR #3's finance snapshot work separate until the canonical finance/wallet/payment source tables are settled; rerun its tests only after its base is reconciled.
6. No schema rollout until the real project's migration ledger is inspected read-only and compared against the final manifest.

No branch was rebased, force-updated, merged, or deployed in this follow-up. No database or secrets were accessed or changed.


## Reconciliation branch and first isolated code port (2026-11-30)

Created a new branch from the current `main`: `integration/reconciliation-2026-11-30`. It does not rewrite PR #2 or PR #4. The branch is the controlled landing area for small, reviewed changes from older draft lines.

### PR #49 — Supabase service-role header compatibility

Opened draft PR #49 from the reconciliation branch to current `main`:
- one shared helper in `backend/app/services/supabase_rest.py`;
- legacy JWT-shaped service-role keys are sent in `apikey` and Bearer headers;
- opaque `sb_secret_*` keys are sent only in `apikey`;
- helper applied to messaging (including the owner-lookup request), moderation, notifications, profile and usage telemetry;
- four unit tests cover new secret keys, legacy JWT keys, optional Prefer header and blank-key rejection;
- new backend unit-test workflow compiles the backend and runs the full pytest suite.

This is a minimal port of the reviewed PR #9/#4 header correction onto current main, preserving current main service logic rather than replacing entire service files from stale branches.

### First CI evidence on PR #49

GitHub Actions started on exact head `3c070f6988d7cc9ca43e27c5e76c930b40f9a96f`:
- Existing Kati check run `46365761786` completed successfully, including JavaScript syntax, Python compile and Kati UI checks.
- New backend unit run `46365761775` was in progress at the time of this update (dependency installation still running; compile and pytest steps pending).
- An earlier push run `46365653198` completed successfully, but it ran on the preceding commit before the final one-line telemetry helper correction. Therefore it is not accepted as final-head backend test evidence.
- PR #49 remains draft and unmerged. No live Supabase call has been performed.

### Scope check

A code search on current main found the five privileged REST call sites addressed by this patch. No other direct `Authorization: Bearer {settings.supabase_service_role_key}` occurrence was returned by that search. This is source-search evidence, not proof of runtime behavior.

### Next gate

Wait for backend run `46365761775` to finish on the exact final head. If it fails, inspect the failed step and correct only that isolated branch. If it passes, request code review and keep PR #49 separate from the much larger integration work. Do not merge or deploy automatically.


### Final CI result for PR #49 (updated 2026-11-30)

The backend workflow `46365761775` completed with conclusion **success** on the exact final PR head `3c070f6988d7cc9ca43e27c5e76c930b40f9a96f`. Its dependency installation, Python compile and full backend pytest steps all completed successfully. The existing Kati workflow `46365761786` also completed successfully on the same head. This is the first verified fresh CI pass on the current-main-based reconciliation branch.

PR #49 remains draft and unmerged. CI does not validate a real Supabase connection or secret key against the user's live project; that remains a separate isolated staging test.


## Critical regression found in the PR #2 migration/API tree comparison (2026-11-30)

A direct file-by-file comparison of the current `main` tree with `integration/clean-review` shows that the older integration tree is not simply missing later commits; it omits specific current-main moderation and notification functionality.

### Database migration differences

Current main contains:
- `0005_moderation_admin.sql`: creates `user_reports`, `user_suspensions`, and append-only `admin_audit_log`, with RLS and server-only moderation state.
- `0010_unique_profile_display_names.sql`: adds the serialized unique display-name trigger.
- `0011_allow_direct_message_notifications.sql`: allows the `direct_message` notification type.

The PR #2 integration tree does not contain those files. Its `0002_storage_and_moderation.sql` explicitly states that it is storage-only and does **not** create moderation reports, bans, appeals or audit-log tables. It instead uses:
- `0010_create_generation_job_rpc.sql`;
- `0011_link_generation_jobs_to_movie_scenes.sql`.

These are not equivalent migrations and cannot replace the current-main functionality. The PR #2 branch's numbered sequence is internally contiguous 0001–0098, but it is not a safe superset of current main. Its earlier base predates current main's later moderation/profile/notification additions. The migration manifest must preserve these current-main objects and account for already-applied migration history without editing old migration files.

### API route differences

Current main's `backend/app/main.py` includes:
- user report submission `/api/reports`;
- admin report listing/review `/api/admin/reports`;
- notifications list/read/read-all `/api/notifications`;
- admin suspension create/list/revoke `/api/admin/suspensions`.

The PR #2 integration branch's `backend/app/main.py` does not contain the corresponding user-report or suspension route set. It has a different support-inbox notification flow. Therefore a wholesale merge of PR #2 would risk removing existing moderation/report/suspension functionality and its UI/API contracts.

### Revised architecture decision — stronger preservation rule

Do **not** treat PR #2 as a merge target or canonical base to which current main should be rebased wholesale. Treat it only as a reviewed source tree for selective porting into the fresh branch based on current main. The reconciliation branch must preserve every current-main feature and migration unless an explicit, tested replacement is approved.

Required preservation checklist before any PR #2 feature is ported:
1. Preserve report submission and admin review endpoints, schemas, UI and database tables.
2. Preserve suspension create/list/revoke and enforcement gates.
3. Preserve append-only moderation audit history and permissions.
4. Preserve unique public display-name enforcement.
5. Preserve direct-message notification type and notification read endpoints.
6. Preserve all current-main migration effects and their actual applied history.
7. Add regression tests that assert these endpoints/tables still exist and remain owner/admin scoped.

This finding supersedes any earlier wording that could be read as PR #2 being the selected canonical integration branch. **Current main is the preservation baseline; the new reconciliation branch is the only safe place for selective integration.**

No production migrations, live database inspection, merge, or deployment was performed.


## Deeper schema compatibility blockers — messaging, notifications and profiles (2026-11-30)

Beyond migration version numbers, the current-main and PR #2 trees define incompatible database shapes under the same table names. These are hard blockers for applying the PR #2 migration chain on top of an existing current-main schema.

| Current main object | PR #2 integration object | Conflict / required decision |
|---|---|---|
| `public.direct_messages` from `0007_direct_messages.sql`: `thread_id`, `sender_id`, `recipient_id`, `body`, `attachments`, `read_at`, edit/delete timestamps | `public.direct_messages` from `0093_private_direct_messaging.sql`: `conversation_id`, `sender_user_id`, `body`, `idempotency_key`; participant FK and different indexes | Same table name, incompatible columns and relationship model. `CREATE TABLE IF NOT EXISTS` will not transform the existing table; later indexes/functions may fail or silently assume wrong semantics. Design a single canonical messaging schema and explicit forward migration. |
| `public.user_notifications` from `0006_notifications.sql`: `user_id`, `type`, `title`, `body`, `data`, `read_at` | `public.user_notifications` from `0094_direct_message_notifications.sql`: `recipient_user_id`, `actor_user_id`, `conversation_id`, `message_id`, `kind`, `dedupe_key` | Same table name, incompatible columns and type constraints. A later `CREATE TABLE IF NOT EXISTS` cannot upgrade the old shape. Define one notification contract supporting report/system/direct-message events and backfill safely. |
| `public.user_blocks` from `0008_user_blocks.sql` | `public.direct_user_blocks` from `0095_direct_messaging_safety_controls.sql` | Parallel block stores can disagree. Choose one canonical block source and enforce it in every messaging ingress. |
| `public.user_profiles` from `0009_user_profiles.sql` | `public.profiles` extended by `0097_creator_profiles_and_discovery.sql` | Two profile stores with different columns, identity and privacy semantics. Map current accounts and profile values; choose one canonical profile read/write source before enabling discovery. |
| `public.user_reports`, `public.user_suspensions`, `public.admin_audit_log` from `0005_moderation_admin.sql` | PR #2 adds `direct_message_reports` in `0095`, but no equivalent platform-wide report/suspension/audit table set was found in its migration tree | Message-level reports do not replace platform-wide moderation reports, account suspensions or append-only admin audit. Preserve current-main moderation. |

### Required migration design before any schema rollout

1. Decide canonical schemas for direct conversations/messages, blocks, notifications, profiles and moderation.
2. Build a column-by-column mapping from current-main tables to the chosen target; identify rows that cannot be mapped without loss.
3. Create forward-only migrations with preflight assertions, explicit backfill, dual-read/write window only if necessary, consistency checks, and rollback/compensation strategy.
4. Do not use `CREATE TABLE IF NOT EXISTS` as a substitute for schema reconciliation; test both empty database and database already containing the current-main schema.
5. Add PostgreSQL integration fixtures for both baselines: pristine Supabase-compatible schema and current-main schema with representative rows. Assert preserved IDs, unread/read states, message attachments/edit/delete history, block behavior, profile visibility and moderation audit.
6. Keep user-facing API contracts stable or version them; verify all frontend routes and two-account access isolation.

The current PR #2 test harness is valuable but builds a minimal test schema and applies selected integration migrations. It does not currently demonstrate a migration from the actual current-main schema with its existing user data into the PR #2 schema. That upgrade path is mandatory before any merge or live migration.

No live Supabase schema or data was inspected or changed.
