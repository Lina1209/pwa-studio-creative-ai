# Supabase migration reconciliation — read-only audit (2026-12-03)

## Scope and safety

Target project: `PWA Studio Cr AI` (`kpfhliahuhdwskldilrl`, eu-central-1).
Repository source inspected: `main`, `supabase/migrations/`.
Live catalog inspected through read-only metadata and SELECT queries.

**No SQL migration was applied. No DDL, DML, grants, policies, storage objects, secrets, or production settings were changed.** Do not run `db push`, `migration up`, `apply_migration`, or replay any file until the baseline and equivalence checks below are complete.

## 1. Repository migration inventory

There are 12 SQL files, but only 11 distinct numeric prefixes because `0005` is duplicated:

| Prefix | File | Main purpose |
|---|---|---|
| 0001 | `0001_initial_schema.sql` | Legacy `studio_projects`, `studio_characters`, `studio_scenes`, `studio_media`; initial `profiles` |
| 0002 | `0002_storage_and_moderation.sql` | Private buckets and broad owner-folder Storage policies |
| 0003 | `0003_ai_usage_metering.sql` | `ai_usage`, service-only |
| 0004 | `0004_assistant_chat_history.sql` | Assistant conversations/messages and update trigger |
| 0005 | `0005_cloud_projects_and_storage.sql` | Canonical `projects`, `studio-media` bucket and owner policies |
| 0005 | `0005_moderation_admin.sql` | Reports, suspensions, admin audit log |
| 0006 | `0006_notifications.sql` | User notifications |
| 0007 | `0007_direct_messages.sql` | Conversation threads and direct messages |
| 0008 | `0008_user_blocks.sql` | User blocks |
| 0009 | `0009_user_profiles.sql` | Community profiles |
| 0010 | `0010_unique_profile_display_names.sql` | Display-name trigger |
| 0011 | `0011_allow_direct_message_notifications.sql` | Adds `direct_message` notification type |

The duplicate `0005` is a migration-ordering defect. Do not rename or renumber historical files in place until the live baseline is reconstructed and every deployment target is known.

## 2. Migration history signal

- Supabase migration listing returned an empty array.
- Read-only catalog inspection found no migration-history relation in `supabase_migrations` or `supabase_internal` matching migration history.
- This means the connector cannot currently establish which repository files were applied by the migration system. It does **not** prove that the live schema is empty or that no SQL was ever run manually.
- The live public schema is populated and materially differs from the earliest repository migration. Therefore an empty migration listing is not permission to replay files.

## 3. Live schema facts

The target project currently has 19 public tables with RLS enabled. Important current names include:

- Core studio: `projects`, `scenes`, `media_assets`, `characters`, `voice_profiles`, `studio_prompts`.
- Assistant: `assistant_conversations`, `assistant_messages`.
- Metering and safety: `ai_usage`, `user_reports`, `user_suspensions`, `admin_audit_log`, `kati_realtime_voice_usage`.
- Community and messaging: `user_profiles`, `user_notifications`, `conversation_threads`, `direct_messages`, `user_blocks`, `profiles`.

No legacy `studio_projects`, `studio_characters`, `studio_scenes`, or `studio_media` tables were found in the current public schema snapshot.

The presence of `scenes`, `media_assets`, `characters`, `voice_profiles`, `studio_prompts`, and `kati_realtime_voice_usage` is not explained by the 12 migration files as currently written. Their creation path must be located in other repository SQL, dashboard/manual SQL, or later code history before creating a baseline.

## 4. Important migration/live differences

### 4.1 0001 is legacy, not a safe baseline

`0001_initial_schema.sql` creates legacy `studio_*` tables and a limited `profiles` shape. Live uses canonical `projects`, `scenes`, `media_assets`, etc. Replaying 0001 now would create parallel legacy tables and policies rather than reconcile the canonical schema. Treat it as historical documentation until proven otherwise.

### 4.2 Storage migrations overlap and differ

- `0002` sets `studio-media` to 250 MiB and includes PDF, then creates owner-folder policies for both `studio-media` and `studio-exports`.
- `0005_cloud_projects_and_storage.sql` subsequently sets `studio-media` to 100 MiB and a different MIME allowlist, and limits its policies to `studio-media`.
- Live `studio-media` is private, 100 MiB, with the 0005-style image/audio/video allowlist. This is consistent with the later desired configuration, not with a standalone replay of 0002.
- Live `studio-exports` is private, 1 GiB, but no direct user Storage policies were found. This differs from 0002's broad owner-folder access to exports and appears consistent with a server-only export design. Preserve this restriction unless the export API contract explicitly requires client access.

**Do not replay 0002 or 0005 storage statements as a repair.** They can overwrite bucket limits/MIME types or widen export access.

### 4.3 Current canonical tables have manual/other-source provenance

The live `projects` table has `owner_id` and current canonical fields. `scenes` and `media_assets` reference `projects`; their current shape is not fully represented by the repository's 0005 file. A migration baseline must be generated from the actual live catalog, not inferred from 0005.

### 4.4 Trigger/function state

Read-only catalog inspection found triggers on `assistant_messages` and `user_profiles`, and public functions including `handle_new_user`, `rls_auto_enable`, `is_admin`, `enforce_unique_user_profile_display_name`, and `consume_kati_realtime_session`. Several are not accounted for by the repository migration list in their current form. Their definitions, grants, and dependencies must be captured before any migration history repair.

## 5. Recommended safe reconciliation sequence

1. **Freeze migration execution.** Keep all current migration files unchanged; no push, repair, or replay.
2. **Capture an authoritative schema-only snapshot** of the target project (tables, columns, constraints, indexes, policies, grants, functions, triggers, extensions, Storage buckets and policies). Use a reviewed schema dump or equivalent read-only catalog export; exclude row data and secrets.
3. **Locate provenance** for the extra live objects (`scenes`, `media_assets`, `characters`, `voice_profiles`, `studio_prompts`, `kati_realtime_voice_usage`) in every repository branch, PR, SQL file, and deployment note.
4. **Build an object-level matrix**: each migration statement vs live catalog object, classified as exact match, partial match, absent, divergent, or unknown. Compare function bodies and policy predicates, not only object names.
5. **Resolve the duplicate prefix in a new forward-only migration plan.** Do not edit already-referenced historical filenames. Establish whether both 0005 files were ever deployed anywhere; if yes, retain immutable history and add a documented forward repair path. If not, produce a reviewed fresh-install sequence with unique prefixes and test it on a disposable Supabase project.
6. **Design a baseline only after the snapshot is reviewed.** The baseline must describe the live canonical schema without creating legacy duplicates or widening privileges. Confirm how Supabase CLI migration repair would record the baseline before using it.
7. **Test on a disposable project**: clean install, upgrade from a representative snapshot, RLS/grant tests, Storage access tests (including denied cross-user and denied direct export access), trigger/function tests, and rollback/recovery rehearsal.
8. **Obtain explicit approval** before any production migration-history repair or schema change.

## 6. Current decision

**Status: BLOCKED — schema baseline/provenance incomplete.**

Safe next work is repository-wide provenance search and construction of the object-level diff matrix. Production migration application is not authorized by this audit and must remain untouched.

## Evidence boundaries

- Repository files: `main` at audit time.
- Supabase target: `kpfhliahuhdwskldilrl` only.
- All live queries were metadata/SELECT only.
- The absence of migration records is reported as an observation, not proof of a clean database.

## 7. Cross-branch provenance check

A repository-wide Git tree scan found two additional pieces of migration evidence:

- The open draft PR #2 branch `integration/clean-review` carries a separate, much larger migration chain through `0098_direct_message_edit_delete.sql`. It is not the same migration history as current `main`; it is a candidate implementation branch, not evidence of production application.
- That branch's early generation migrations still include `0011_link_generation_jobs_to_movie_scenes.sql` and `0012_create_scene_generation_job_rpc.sql`, which explicitly depend on legacy `studio_projects`, `studio_scenes`, and `studio_media`. The live project uses `projects`, `scenes`, and `media_assets`. The branch therefore cannot be treated as a ready-to-apply production chain.
- PR #2 remains draft and GitHub reports it unmergeable/dirty; it changes 273 files and is not an acceptable one-step migration delivery.
- The existing `docs/PIXEL_WORK_MIGRATION_BASELINE_AUDIT.md`, `docs/PIXEL_WORK_SUPABASE_RECONCILIATION.md`, and `docs/PRODUCTION_SCHEMA_RECONCILIATION_AUDIT_2026-11-30.md` independently record the same central blocker: the live schema cannot be reconstructed by replaying the current migration files.

### Migration ledger clarification

A prior live snapshot also found `storage.migrations` exists. That is the Storage subsystem's own migration ledger, not the application's `supabase_migrations.schema_migrations` history. The app migration listing remains empty. Do not interpret the Storage ledger as proof that app migrations were applied.

This cross-branch review strengthens the decision: do not cherry-pick or replay the PR #2 chain wholesale. Any reusable migration must be extracted as a small additive slice, remapped to the current canonical tables, and validated against an exact disposable baseline.
