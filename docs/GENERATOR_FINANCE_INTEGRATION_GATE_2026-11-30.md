# Generator + Finance Integration Gate — 2026-11-30

## Scope
Read-only review of PR #2 (finance/reliability foundation), PR #26 (shared generator foundation), PR #31 (Gemini TTS correction), PR #39 (character library), PR #54 (legacy media compatibility), and PR #55 (audit). No production database, Render deployment, provider spend, payment, or merge action was performed.

## Executive decision
**Do not merge or deploy the generator stack yet.** PR #2 contains the strongest durable-generation and finance architecture, but its latest reviewed head has failing PostgreSQL integration CI. Generator PRs are stacked on unmerged branches and carry overlapping migration version numbers with PR #2 and with the existing main migration history. Live Supabase schema is not a clean target for either migration chain.

## Current PR state observed
| PR | Branch -> base | State | CI evidence | Gate |
|---|---|---|---|---|
| #2 | integration/clean-review -> main | open, draft; 273 changed files | Head 11abb23: two workflow runs failed; syntax/unit job passed, PostgreSQL integration failed | Blocked |
| #26 | feature/studio-generators-foundation -> feature/kati-guest-chat-foundation | open, draft | No workflow run found for exact head bd608e0 in inspected Actions history | Blocked; parent dependency |
| #31 | fix/gemini-tts-interactions-api -> feature/studio-generators-foundation | open, draft | No exact-head CI run found | Blocked; child of #26 |
| #39 | feature/character-library-v1 -> feature/reuse-saved-image-as-reference | open, draft | No exact-head CI run found | Blocked; separate character schema |
| #54 | fix/generator-media-legacy-compat -> feature/studio-generators-foundation | open, draft | Backend unit test run 46388539549 passed on exact head 6bd3f65 | Partial only; no live schema/Storage test |
| #55 | design/atomic-generation-credit-reserve -> PR #54 branch | open, draft | No exact-head CI run found | Documentation/audit only |

PR #2's changed-file count is 273 (not 161 as its description says); correct the description before review/merge. Its head has no successful status checks. Two Actions runs for the same SHA failed at the PostgreSQL integration step named "Verify private direct messaging isolation and idempotency". Earlier steps in that job passed; later migration/concurrency/payment tests were skipped after the failure. The syntax, Python compile, backend unit tests and manifest job passed. This means the finance branch is not validated end-to-end even though its unit suite passed.

## Migration collisions and lineage hazards
1. PR #2 brings a large migration sequence from 0002 through 0098. Its sequence includes 0005_cloud_projects_and_storage.sql, while live main already has a migration with that same name/number. The two trees must not be treated as a single linear migration history.
2. PR #26 separately adds migrations 0015, 0016 and 0017 for quote idempotency. PR #2 uses those same numeric slots for terminal failure, hardened job idempotency and provider-operation journal work. Applying both chains by filename order would collide and may silently skip or misapply schema changes.
3. Live production has no verified migration ledger and has schema objects whose origin is not proven. PR #2's migration assumptions therefore cannot be inferred from the fact that a few table names already exist.
4. PR #39 creates studio_characters and studio_character_references; live uses characters. Its media service expects normalized media_assets fields absent from live. Do not create a second character model or apply this migration unchanged.
5. PR #26 migration 0013 uses CREATE TABLE IF NOT EXISTS media_assets; because live already has a legacy table, that clause will not add the missing normalized columns. PR #54 adds the legacy required fields file_name, file_type, and storage_path, but it does not resolve the other absent normalized fields kind, bucket_id, object_path, and generation_job_id. PR #54 is a useful partial adapter, not a complete live-schema compatibility fix.
6. PR #26's dependency on the Kati guest foundation and the #31/#54 children must be resolved as a deliberate stack, not by merging a child branch directly to main.

## Recommended integration order
**Phase 0 — Freeze and map.** Keep production on main. No migrations or provider calls. Export a schema-only snapshot from a disposable clone of the live PostgreSQL 17 schema and record every table, column, constraint, policy, grant, trigger, bucket and migration file hash.

**Phase 1 — Stabilize finance foundation.** Fix the direct-messaging PostgreSQL integration failure in PR #2, rerun the complete CI suite on the exact new head, reconcile the 273-vs-161 file count, and replay the entire migration set from a clean PostgreSQL 17 database. Then replay against a sanitized clone of the live schema, checking for every existing-object conflict and RLS/grant regression. Review migrations in small thematic slices rather than one 273-file merge.

**Phase 2 — Define one canonical media/character model.** Decide whether to extend live characters and media_assets or perform a controlled migration to a normalized model. Keep one character table and one media asset table. Include database-level owner-bound relations between project, scene, character and media. Ensure upload validation, private bucket, signed URL expiry and server-side authorization are covered by integration tests.

**Phase 3 — Integrate image generation first.** Route image quote creation through the PR #2 signed, owner-bound pricing quote and atomic job/outbox/credit-hold path. A quote confirmation must be bound to owner, request hash, price version, expiry and maximum debit/provider cost. Worker must persist its provider-operation journal before submission, use stable idempotency, validate bytes/MIME/size, store privately and settle or release the hold exactly once. Do not allow browser writes to financial job state.

**Phase 4 — Add video, then music and speech.** Each modality gets a provider adapter, durable worker lifecycle, quota and provider-cost reservation, cancellation/recovery, idempotency and private result storage. Speech/TTS fix (#31) is included only after exact-head tests and provider contract verification. Do not make paid live calls without a separately approved small test budget.

**Phase 5 — Acceptance and controlled release.** Test two authenticated users and an unauthenticated guest; verify cross-owner project/scene/character/media access is denied; repeat identical requests and simulate timeouts, worker crashes, provider ambiguity, cancellation and Storage failure; prove no duplicate provider charge, duplicate credit debit or public media exposure. Only then consider a reviewed migration and a separate deployment approval.

## Required CI and acceptance gates
- PR #2: all 99 migration files in its candidate chain apply from a clean database; all integration tests complete; concurrency tests pass; PostgreSQL version matches production (17), not only CI's PostgreSQL 16 service.
- PR #26/#31/#39/#54: exact-head CI, frontend syntax, backend tests, migration tests, RLS/ownership tests and contract tests.
- Live-schema clone: zero destructive changes; no accidental parallel tables; no IF NOT EXISTS false-positive where columns are still missing.
- Generator flow: quote -> explicit confirmation -> atomic reservation -> durable worker -> provider journal -> private Storage -> final settlement.
- Privacy: private-by-default media; explicit per-asset sharing; prompt hidden by default; no signed URLs in logs, analytics, public metadata or long-lived browser storage.
- Finance: customer credits and provider USD cost are separate; no charge above consented maximum; idempotent settlement/refund; no client-side mutation of wallet, hold, ledger or provider cost.

## Status of this audit
This document records repository and CI evidence only. It does not certify a real provider request, deployed worker, live Storage roundtrip, payment checkout, or production migration. Production remains unchanged.


## Follow-up: exact PostgreSQL CI failure and isolated patch
After inspecting the failed job log for PR #2 head 11abb23, the failure is now identified precisely:
- Migration 0093 defines direct_messages_body_length as requiring 1..5000 non-whitespace characters.
- Migration 0098 soft-deletes a message by setting body='' and deleted_at=now().
- The existing CHECK constraint still rejects the empty redacted body, so delete_direct_message() fails inside the direct-message integration test.
- The failure is a migration/constraint mismatch, not a transient database outage.

A narrow patch was committed to the PR #2 branch:
- Commit: 2f5e2ad6250f87c5248630854877a66e087e2029
- File: supabase/migrations/0098_direct_message_edit_delete.sql
- It replaces the body constraint so an empty body is permitted only when deleted_at is non-null; non-deleted messages still require 1..5000 non-whitespace characters.
- It preserves the existing soft-delete redaction behavior and service-role-only mutation RPC grants.

**Verification status:** the patch is committed and PR #2 now points to this commit, but GitHub Actions has not yet reported a run for the new SHA at the time of this audit update. Therefore the fix is plausible and narrowly scoped, but is not yet marked CI-passing. Do not merge until the full PostgreSQL integration job passes and all later skipped checks complete.


## Follow-up: PostgreSQL 17 CI gate passed
The CI workflow on PR #2 was updated to use PostgreSQL 17, matching the live production major version. The new head is `5fed507113b953574bab7e2d53c39dacc8791c4c`; Actions run `46392447491` completed successfully. Both the syntax/backend-unit/manifest job and the PostgreSQL migration integration job passed, including the direct-message edit/delete test and the later payment/concurrency checks that had previously been skipped after the original failure.

This establishes that the candidate migration/test suite passes on a clean PostgreSQL 17 CI database. It does **not** establish compatibility with a clone of the live Supabase schema, nor does it validate provider adapters, worker deployment, Storage roundtrips, or payment activation.

GitHub reports PR #2 `mergeable_state=dirty` at this head. This is a separate merge-conflict gate. Do not merge or retarget branches until the exact conflicting paths are identified and reconciled. Production remains unchanged.


## Follow-up: PR #2 divergence and merge-conflict investigation
A fresh comparison against current `main` shows that PR #2 is substantially behind the live development branch:
- Merge base: `6bb6eb91152ff14045e4d82d928cf073dfe0ad97`.
- PR head: `5fed507113b953574bab7e2d53c39dacc8791c4c`.
- Current main has advanced 163 commits; the PR branch has 719 commits after the merge base.
- The compare endpoint reports 29 files changed on main and 273 on the PR branch, with 11 overlapping paths.
- GitHub reports `mergeable_state=dirty`; the PR is not mergeable as-is.

The overlapping paths are:
`README.md`, `app.js`, `backend/README.md`, `backend/app/core/config.py`, `backend/app/main.py`, `backend/app/schemas.py`, `backend/app/services/auth.py`, `docs/IMPLEMENTATION_ROADMAP.md`, `index.html`, `styles.css`, `sw.js`.

### High-risk semantic overlaps
1. **Admin identity configuration:** current main supports singular `OWNER_USER_ID` with a transitional `OWNER_EMAIL` fallback. PR #2 changes this to a server-only `OWNER_USER_IDS` UUID allowlist and removes email-based admin assignment. The stronger UUID-only policy is desirable, but it must be migrated deliberately and the verified owner UUID must be configured before any release. Otherwise the owner can lose admin access.
2. **Kati and community features:** current main has newer Kati Russian assistant, community moderation, reports, notifications, direct messaging and suspension-protection work. PR #2's older snapshots of `app.js`, `index.html`, `backend/app/main.py`, and schemas must not overwrite these newer features.
3. **Frontend/service-worker overlap:** current main has recent Mini Cinema, AI assistance, video-title, voice workflow, and Kati changes. The PR's large frontend snapshots and service-worker cache changes require functional reconciliation, not automatic conflict resolution.
4. **Backend overlap:** current main has additional auth, community, suspension, notification, and conversation-history routes. The PR's much larger backend includes new finance/generation/support services. Route and schema integration must preserve both sets.

### Decision
Keep PR #2 draft and do not merge it wholesale. Passing PostgreSQL 17 CI validates its isolated migration/test chain only; it does not resolve the branch divergence or prove the combined current-main application works. The safer path is to extract and integrate small reviewed slices onto current main: (a) security/auth hardening after owner UUID configuration plan, (b) backend generation/quote/credit foundations, (c) frontend integration preserving current Kati/community/Mini Cinema, and (d) payment foundation only after a separate provider and compliance review. Re-run the full PostgreSQL 17 and backend/frontend tests after each slice. No production migration, secret change, merge, or deployment has been performed.


## Follow-up: focused authentication hardening PR #56
A separate, small auth-hardening PR was created directly from current main:
- PR #56: `security/auth-hardening-review-2026-11-30`
- It adds an 8 KiB bearer-token limit before JWKS lookup, bounded JWKS timeout/cache lifespan, explicit `role=authenticated` enforcement, canonical UUID subject validation, and six focused regression tests.
- Existing `OWNER_USER_ID` and transitional `OWNER_EMAIL` behavior are preserved; no Render environment change or owner UUID guess is made.
- GitHub Actions run `46393471538` completed successfully on head `7395fdc9cff6d77ac43b83cea9ff4cd2ca9b3e4d`.

This is a green isolated CI result, not a production release. PR #56 remains draft and unmerged pending review. No Supabase, Render, secrets, or production data were changed.

## Follow-up: generator-to-media compatibility review
The generator candidate stack was re-read at the exact PR #54 head (`6bd3f65532ec23be7f9db8635cf556e91a47eba9`) and its base generator branch (`bd608e01040af06fc95cdfd6a3fd8c12ef0bc992`).

### Confirmed blockers
1. **The compatibility helper is only partial.** `media_asset_compat.py` derives the required legacy fields `file_name`, `file_type`, and `storage_path`, but candidate generator flows still target normalized fields such as `kind`, `bucket_id`, `object_path`, and `generation_job_id`. Those columns do not exist in the live `public.media_assets` table. The helper therefore does not make the generator stack compatible with production.
2. **The candidate migration cannot repair this with IF NOT EXISTS.** Its `CREATE TABLE IF NOT EXISTS public.media_assets` sees the live legacy table and skips creation; it does not add the normalized columns. Later statements and services can still fail against the live schema.
3. **Job admission is not a finance reservation.** `create_generation_job` creates an `awaiting_confirmation` row with no immutable server quote, no atomic wallet hold, no idempotency reservation, and no provider budget cap. `confirm_generation_job` changes the status to queued and records consent only; it explicitly does not call a worker. This is a useful request-state prototype, not a billable generation lifecycle.
4. **Candidate RLS gives the browser excessive job authority.** The draft migration grants authenticated users SELECT/INSERT/UPDATE/DELETE on `generation_jobs` with owner-only RLS. Owner scoping is not enough for financial state: a browser must not be able to set status, confirmation timestamps, actual provider cost, or terminal job state. These transitions belong to trusted server/RPC/worker paths.
5. **Provider adapters are not proof of a deployed execution system.** Image, music and speech adapters perform synchronous provider HTTP requests; the video adapter starts an asynchronous interaction and requires status/result retrieval. The repository evidence does not establish a durable worker deployment, crash recovery, provider operation journal, or end-to-end Storage roundtrip. Provider calls can incur cost and must not be wired into the current request handlers before quote/hold admission and durable execution exist.
6. **Capability flags are configuration claims, not live readiness tests.** `generation_capabilities` derives “ready” from key/storage presence and a configured paid tier. It does not prove provider entitlement, model availability, billing state, or Storage write/read access. UI must describe this as configured/unverified until a health probe and safe end-to-end test exist.
8. **The compatibility SQL draft does not yet close the live media metadata write boundary.** It adds server-managed generation-job read-only access, but it does not explicitly revoke existing authenticated INSERT/UPDATE/DELETE grants on `media_assets` or replace its live owner-only write policy. Because the current live table permits authenticated owner-scoped writes, forged metadata remains possible unless a separate migration and frontend compatibility review deliberately move writes behind trusted backend routes. Do not revoke these grants in production without verifying all current consumers.
7. **Storage metadata and object upload need one trusted boundary.** The server must validate file signatures, MIME, byte limits, owner folder, project/scene ownership, and private bucket before inserting metadata. Browser clients must not be able to forge generation results or attach arbitrary storage paths.

### Integration decision
- Do not merge PR #26, #31, #39, or #54 as a stack into current main.
- Do not apply candidate migration `0013_generation_jobs_and_assets.sql` to live Supabase.
- Do not enable provider calls from current UI or mark image/video/music/speech studios production-ready.
- First design a single reviewed media contract against the actual live legacy schema, or a separately reviewed additive migration with explicit backfill/rollback and clone testing. Do not maintain two competing media asset models.
- Then implement trusted generation admission: signed immutable quote, owner-bound idempotency key, atomic credit hold plus outbox, worker-only state transitions, provider operation journal, actual-cost settlement/refund, and private Storage persistence.
- Change candidate RLS so browser users can read only their own job status; no direct client insert/update/delete of job or finance state.
- Only after the above, connect each provider adapter behind the worker and run contract tests with mocked providers before any separately approved paid live test.

This review is static repository analysis plus existing CI evidence. It does not call providers, alter production, or incur charges.


## Follow-up: PR #54 compatibility helper CI completed
The corrected PR #54 head `aa3c9208fd04e81c7f5b2252569cbdb0a8cac7e8` completed GitHub Actions run `46393958526` successfully (Backend unit tests). The run reports the exact head SHA and completed with `conclusion=success`.

This confirms the focused backend unit-test workflow passes after the draft SQL delimiter correction. It does **not** validate the draft SQL against PostgreSQL, prove compatibility with the live `media_assets` schema, test RLS/grants, run Storage roundtrips, or make PR #54 safe to merge. PR #54 remains a partial compatibility adapter on the generator candidate branch, not a production-ready integration. The normalized-column and trusted-write-boundary blockers above remain open. No production system was changed.


## Follow-up: trusted quote admission and actual worker modality boundary
A focused read of the candidate finance service, API routes, database RPCs, and worker runtime confirms the intended admission chain is present in code, with an important scope limit:

1. `create_plan_credited_generation_job()` recomputes the canonical request hash and verifies the HMAC-signed quote against the verified user UUID, job type, configured provider/model, idempotency key, project/scene target, expiry and signing secret before calling the service-role RPC. The browser does not supply the credit amount as authority; the backend derives it from the verified quote.
2. `create_plan_credited_generation_job_with_outbox` is intended to atomically create the job, outbox event, credit hold, wallet reservation, append-only reserve ledger entry and plan quota reservations. This is the right transaction boundary for admission, subject to PostgreSQL integration and adversarial replay/concurrency tests.
3. The lower-level `create_credited_generation_job_with_outbox` SQL RPC itself accepts a quote JSON and amount as parameters and does not independently verify the HMAC. Its safety therefore depends on remaining service-role-only and being called exclusively through the backend function that verifies the quote. Do not expose that RPC to authenticated/anon clients or add a route that calls it without the Python quote verification step.
4. The execution runtime is deliberately not wired into FastAPI and has no automatic production startup. The worker contract currently accepts only `image_generation`; it has no video, audio or speech processor. The runner is dependency-injected and the deployment composition root/adapters are intentionally absent. The health response also reports image generation unavailable because no provider is registered. The video/audio/speech job routes are admission contracts, not proof those modalities can execute.
5. Therefore the first implementation milestone must remain **image-only**, after the canonical media contract, real provider adapter, private Storage adapter, separately deployed worker, and mocked-provider/recovery tests are complete. Video, music and speech must remain visibly unavailable until each has its own worker implementation and end-to-end acceptance tests.

This is a static code review of the candidate branch. It does not authorize enabling flags, configuring a paid provider, making a provider call, or deploying a worker. Production remains unchanged.


## Unified media-library design follow-up
A new docs-only design artifact has been added: `docs/UNIFIED_PRIVATE_MEDIA_LIBRARY_DESIGN_2026-11-30.md` (commit `1e1c3248c809650d7bacee9e33f6658f41d1e0d6`). It defines one canonical asset identity, legacy-field dual-write/backfill strategy, private Storage rules, same-owner relationship invariants, per-asset capability grants, safe public serializers, API contracts, deletion/retention states, and staged rollout/acceptance tests. It explicitly does not add or execute SQL, change live grants, expose public sharing, or alter production. The key immediate gate remains schema reconciliation against the actual live `media_assets` shape before any candidate media route can be integrated.


## Media-library screen/API integration audit (2026-11-30)
- Added `docs/MEDIA_LIBRARY_SCREEN_API_INTEGRATION_AUDIT_2026-11-30.md` (commit `083e8f0137acc7ea2664ddebd27f8be028d88043`).
- Current `main` Media Library is an empty placeholder; no asset upload/list/preview/download/delete API or browser Storage flow was found in the inspected paths.
- The generator candidate replaces that placeholder with image/video generation forms and a generation-job list, not a unified media-asset gallery. It also adds local-only audio/video preview in the editor.
- Candidate route registration has generation/job endpoints but no general media-asset CRUD/list, favorites, collections, versions, sharing, or per-asset permissions.
- Next safe slice: owner-scoped, read-only, cursor-paginated asset listing and preview contract against the verified legacy live schema; defer upload, sharing, browser Storage writes, and generator-to-gallery integration until the schema and worker/storage lifecycle are verified.
- Read-only inspection and documentation only; no app code, DB, Storage, grants, provider settings, or deployment changed.


## Generator storage persistence and recovery audit (2026-11-30)
- Added `docs/GENERATOR_STORAGE_PERSISTENCE_AND_RECOVERY_AUDIT_2026-11-30.md` (commit `b516519880794e416996ea56f61107941e95a1d4`).
- The candidate image/video/music/speech services write normalized `media_assets` fields absent from the verified live table and call `generation_jobs`, which has not been found in the live schema.
- PR #54's compatibility helper populates legacy `file_name`, `file_type`, and `storage_path`, but its call sites still send missing normalized columns; it is partial, not complete compatibility.
- Video completion is driven by the user's status-poll request; no separate durable worker/reconciler is wired. Image/music/speech provider calls run synchronously in HTTP requests.
- Quote IDs are deterministic prompt/settings hashes with read-before-create replay checks, not expiring atomic one-time reservations. Concurrent requests can race; repeated identical prompts can be blocked indefinitely.
- Private bucket, server-side service-role use, owner-derived object paths, and one-hour signed URLs are positive foundations, but lifecycle cleanup is best-effort and file signatures/metadata stripping/cost settlement remain incomplete.
- Recommendation: do not merge generator routes or apply their migrations to production. First reconcile schema, then implement atomic signed quote/credit admission and a durable image-only worker with recovery and mocked-provider tests.
- Documentation-only; no provider calls, Storage writes, database changes, grants, secrets, or deployments.


## Generator migration vs live-schema preflight (2026-11-30)
- Added `docs/GENERATOR_MIGRATION_LIVE_SCHEMA_PREFLIGHT_2026-11-30.md` (commit `a80ab842d6c881901ae52c846f3355b606d2a0a1`).
- Re-read the live Supabase schema using read-only queries: `media_assets` has only the legacy eight columns; `generation_jobs` does not exist; the live owner-only ALL policy and authenticated CRUD grants remain.
- Candidate migration `0013_generation_jobs_and_assets.sql` is incompatible: `CREATE TABLE IF NOT EXISTS media_assets` does not add normalized columns to the existing table. The later policy references missing `bucket_id` and `object_path` and fails. Since the migration is not explicitly transaction-wrapped, earlier job-table creation/grants may be left partially applied.
- The candidate also gives authenticated full CRUD over finance-bearing generation job state. Do not apply it.
- PR #54's draft compatibility SQL improves job-table access to authenticated SELECT-only, but does not remove the existing authenticated write policy/grants on `media_assets`; it is not yet a complete media write-boundary migration.
- The report defines a disposable PostgreSQL 17 negative test to reproduce the failure and positive tests for transactional migration, grants/RLS, owner isolation, replay/concurrency, Storage, worker recovery and actual-cost settlement.
- Documentation only. No SQL was executed on production; no provider, Storage, payment, secret, grant or deployment changes.


## Disposable PostgreSQL 17 migration regression test added (2026-11-30)
- Added a test-only fixture at `tests/postgres/live_media_assets_fixture.sql` that reproduces the verified legacy eight-column `media_assets` table, its owner RLS policy, and authenticated CRUD grants.
- Added `tests/scripts/test_generator_migration_legacy_schema.sh`. It runs candidate migration 0013 only against a disposable PostgreSQL database, expects the missing `bucket_id` / `object_path` policy error, and asserts the non-transactional partial-application sentinel plus unsafe authenticated CRUD grants on `generation_jobs`.
- Added isolated workflow `.github/workflows/generator-migration-preflight.yml` using PostgreSQL 17 service container. It runs on pushes to this audit branch and matching PR changes; no production credentials or provider keys are used.
- Workflow run `46395536476` was observed in progress at the time of this note; **no passing result is claimed yet**. Check the linked run before treating this regression test as validated.
- This test intentionally proves the current candidate migration is unsafe; it does not approve or execute the PR #54 draft compatibility SQL.
- All database work in this workflow is ephemeral CI-only. No hosted Supabase, Render, Storage, paid provider, payment, or production system is involved.
