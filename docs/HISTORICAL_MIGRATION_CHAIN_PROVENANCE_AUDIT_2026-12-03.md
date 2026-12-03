# Historical Migration Chain Provenance Audit — 2026-12-03

## Scope and safety

Read-only source inspection of the historical pull request #2 branch `integration/clean-review` and its migration files, compared with the already recorded read-only target-project/catalog findings and canonical-branch migration inventory.

This document does not authorize or perform any SQL execution, migration replay, schema changes, privilege changes, Storage changes, or deployment. The historical branch is not a production baseline.

## Source inventory confirmed

Pull request #2 changes 273 files, including a substantial migration series under `supabase/migrations`. The changed-file inventory includes:

- `0002_storage_and_moderation.sql`
- `0005_cloud_projects_and_storage.sql`
- `0006` through `0098` in a largely sequential feature series
- migration tests for generation jobs, payment, admin audit, messaging, privacy governance, support inbox, creator profiles, and analytics.

The PR #2 migration series is materially broader than the current canonical integration branch, whose migration directory was previously inventoried as 11 SQL files with a duplicate `0005` prefix and whose latest migration is `0011_allow_direct_message_notifications.sql`.

The changed-file list is not proof that PR #2 contains a complete, replayable baseline. In particular, it does not establish the provenance or exact historical state of every prerequisite migration, nor does it establish that the live project was created by this chain.

## Relevant historical quota/admission design

### AI request admission — migration 0029

The historical migration `0029_ai_request_admission.sql` defines:

- `public.ai_request_admission_windows` keyed by user and minute window;
- `public.ai_request_admission_reservations` with request ID, user, endpoint, state and timestamps;
- RLS enabled with direct access revoked from PUBLIC, anon and authenticated, and service_role access granted;
- SECURITY DEFINER functions `reserve_ai_request` and `finish_ai_request`, with EXECUTE restricted to service_role;
- per-user and global advisory transaction locks, request idempotency, per-minute request ceilings and per-user/global concurrent reservation ceilings.

Later historical migrations extend this model:
- `0047_movie_ai_endpoint_admission.sql` expands endpoint CHECK constraints;
- `0048_align_ai_admission_rpc_endpoints.sql` updates the RPC allowlist to match;
- `0049_ai_daily_admission_limits.sql` adds rolling daily ceilings;
- `0059_ai_monthly_admission_limits.sql` adds monthly ceilings.

These files are historical design references only. Their existence on the old branch does not prove that these objects exist in the target Supabase project or that the migrations are safe to replay there.

### Messaging and abuse controls — migrations 0093–0096

The historical chain defines a separate direct-messaging schema and service-only RPC pattern:
- `0093_private_direct_messaging.sql`: conversations, participants, messages, idempotency and service-only RPCs;
- `0094_direct_message_notifications.sql`: private notification rows and a service-only notification RPC;
- `0095_direct_messaging_safety_controls.sql`: directional blocks, reports, and a trigger that enforces block and per-conversation rate checks;
- `0096_direct_messaging_moderation_console.sql`: moderation workflow additions (source inventory confirms the file; detailed semantic review remains outstanding).

This is not interchangeable with the current canonical backend's messaging implementation. The live project and current code have their own table names and service contracts; no automatic schema merge is safe.

### Creator discovery — migration 0097

The historical migration adds username, bio, visibility, discoverability and direct-message preferences to `public.profiles`, adds username/discovery indexes, and replaces the conversation-creation function to enforce recipient message preferences. This overlaps conceptually with current creator-profile functionality but must not be replayed or transplanted without an object-by-object schema and policy diff.

## Known incompatibilities and replay hazards

1. **Different schema generations.** Earlier inspected historical migrations refer to legacy `studio_projects`, `studio_characters`, and `studio_scenes`. The target project currently exposes canonical `projects`, `characters`, `scenes`, and `media_assets`; the legacy tables are not the current canonical model.
2. **Migration ledger unavailable.** The target project did not expose the expected application migration ledger, and the Supabase migration listing was empty in the prior read-only audit. Storage's own migration ledger is not an application migration ledger.
3. **Migration numbering collision.** The current canonical migration directory contains two distinct `0005` files. This must be reconciled before any ordered replay or new production migration.
4. **Storage policy drift.** Historical `0002_storage_and_moderation.sql` was previously found to grant owner-folder user access to both `studio-media` and `studio-exports`, while the live `studio-exports` bucket currently has no direct user policies. Replaying that migration could widen access.
5. **Storage configuration drift.** Historical `0002` sets a different `studio-media` size/MIME configuration from later `0005`; the live configuration matches the later 100 MiB allowlist, not the earlier 250 MiB/PDF setting.
6. **Object coverage mismatch.** The live target includes tables and columns not explained by the current canonical migration directory, including `voice_profiles`, `studio_prompts`, `kati_realtime_voice_usage`, and newer media/character relationships.
7. **Quota RPC absence.** Prior read-only catalog checks on the target found no `consume_message_rate_limit` or `consume_ai_rate_limit` functions and no public rate/quota tables. The historical AI admission family is a different API and cannot be assumed present.
8. **Backend contract mismatch.** Current direct messaging uses a read-then-insert rate check in application code. The historical chain uses a different schema and trigger/RPC model. A transplant requires explicit contract design and tests, not just copying SQL.

## Decisions

- Keep PR #2 as a historical source reference; do not merge it wholesale.
- Do not replay PR #2 migrations or infer that they were applied to production.
- Do not transplant the historical AI admission or messaging SQL directly into the live project.
- Continue using disposable PostgreSQL fixtures to validate algorithmic behavior.
- Before any production migration is proposed, reconstruct a verified baseline using:
  1. complete historical commit/tree provenance;
  2. a full object-level comparison of tables, columns, constraints, indexes, triggers, functions, grants, RLS policies and Storage policies;
  3. explicit mapping from each live object to its source migration or documented manual creation;
  4. reviewed forward-only migration steps and rollback/restore plan;
  5. disposable replay tests against the reconstructed baseline;
  6. a separately approved production change window.

## Next safe work

1. Inspect the full SQL bodies of the historical migrations that appear relevant to the current live schema and identify their prerequisite objects.
2. Compare those definitions with the current canonical migrations and backend API contracts.
3. Produce a migration provenance matrix (historical source → current branch source → live catalog evidence → compatibility status).
4. Keep all work read-only until the matrix is complete and the user separately approves any production changes.
