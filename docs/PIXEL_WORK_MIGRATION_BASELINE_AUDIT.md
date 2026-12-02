# Pixel Work: repository migration-baseline audit

**Status:** read-only repository audit; no database fixture or SQL was generated.  
**Reviewed ref:** repository `main` as inspected on 2026-12-02.  
**Purpose:** determine whether the checked-in migration history is sufficient to construct a trustworthy disposable PostgreSQL 17 baseline.

## 1. Result

**The repository migration history is not sufficient to reconstruct the live Supabase schema exactly. Do not treat a replay of the current `supabase/migrations` directory as a faithful production baseline.**

The main branch currently contains twelve SQL files:
- `0001_initial_schema.sql`
- `0002_storage_and_moderation.sql`
- `0003_ai_usage_metering.sql`
- `0004_assistant_chat_history.sql`
- `0005_cloud_projects_and_storage.sql`
- `0005_moderation_admin.sql`
- `0006_notifications.sql`
- `0007_direct_messages.sql`
- `0008_user_blocks.sql`
- `0009_user_profiles.sql`
- `0010_unique_profile_display_names.sql`
- `0011_allow_direct_message_notifications.sql`

There are **two distinct files with the same `0005` numeric prefix**. A migration runner that sorts by filename can order them lexically, but the duplicate prefix is still a migration-history hygiene problem and may conflict with tooling that expects unique version identifiers. Do not rename or reorder already-used migration files without reconciling deployment history.

## 2. Schema drift visible in repository history

### 2.1 Initial legacy schema

`0001_initial_schema.sql` creates:
- `public.studio_projects` with `user_id`;
- `public.studio_characters`;
- `public.studio_scenes`;
- `public.studio_media`.

The scene/media/character tables use `user_id` and project references to `studio_projects`.

### 2.2 Later cloud-project schema

`0005_cloud_projects_and_storage.sql` separately creates `public.projects` with `owner_id`, plus settings and project metadata. It does not rename or migrate `studio_projects` into `projects`, and it does not provide a complete migration of the legacy `studio_scenes` / `studio_media` data model to the live `scenes` / `media_assets` tables.

### 2.3 Current live schema evidence

The separate read-only Supabase inspection recorded in `PIXEL_WORK_SUPABASE_RECONCILIATION.md` found the current project uses `projects`, `scenes`, and `media_assets`; the inspected schema did not contain the legacy `studio_projects`, `studio_scenes`, or `studio_media` objects required by parts of PR #2.

This proves the repository's checked-in migrations are not a complete representation of the current live schema. It does **not** prove how or when the live schema was transformed.

## 3. Additional migration-chain caveats

- `0002_storage_and_moderation.sql` assumes Supabase-managed `storage.buckets`, `storage.objects`, and `storage.foldername()` exist. A plain PostgreSQL container does not provide these objects.
- `0001_initial_schema.sql` assumes Supabase `auth.users`, `auth.uid()`, and the `authenticated` role.
- `0003_ai_usage_metering.sql` depends on `auth.users` and creates telemetry, not finance.
- `0005_moderation_admin.sql` grants to `service_role`; this role and its bypass-RLS behavior must be represented carefully in a Supabase-compatible fixture.
- The migration files contain manual-application comments and `if not exists` clauses, but these are not a reliable substitute for a recorded migration ledger or exact applied schema diff.
- The live audit found no `supabase_migrations.schema_migrations` table and the connector migration listing was empty. This prevents a definitive mapping from checked-in filenames to applied production versions.

## 4. Why we are not generating a fake baseline

A fixture that simply replays `0001`–`0011` would create the legacy `studio_*` schema and fail to match the actual live project. A fixture that instead invents `scenes` and `media_assets` from table names alone would guess at columns, constraints, RLS, grants, indexes, triggers, and foreign keys.

Either approach could produce misleading green tests. That is worse than an explicit blocker.

The repository also contains read-only diagnostic SQL:
- `supabase/diagnostics/inspect_cloud_storage.sql`;
- `supabase/diagnostics/inspect_full_security_reconciliation.sql`.

These scripts enumerate schema/security metadata but are not a stored schema snapshot and do not provide table definitions/data needed to bootstrap the live database.

## 5. Safe fixture strategy

Proceed only after a sanitized, reviewed schema snapshot is captured from the intended project using read-only metadata queries and reconciled with repository/deployment evidence.

Required sanitized snapshot:
1. PostgreSQL version and installed extensions.
2. Application table definitions (columns, types, defaults, constraints, indexes).
3. Foreign keys and referenced table/column definitions.
4. RLS enabled/forced flags and complete policy expressions.
5. Table, sequence, and function grants for relevant roles.
6. Function definitions, owners, SECURITY DEFINER flags, fixed search paths, and execute ACLs.
7. Triggers and trigger function definitions.
8. Minimal Supabase auth/storage compatibility stubs required by the specific test scope.
9. A clear statement of which objects are exact copies of metadata and which are test-only shims.

Do not export real user rows, email addresses, storage object names, tokens, secrets, or provider configuration. Use synthetic users and synthetic projects only.

The first Pixel database tests should target only Pixel-owned tables and narrowly defined test roles. Avoid replaying unrelated community, media, moderation, and payment migrations just to construct a test environment.

## 6. Immediate next actions

1. Preserve the duplicate-prefix finding; do not silently rename either migration.
2. Obtain a complete read-only schema metadata snapshot from the intended Supabase project (the exact project ref is recorded in the parent reconciliation document).
3. Compare the snapshot with every checked-in migration and known deployment/backup evidence.
4. Mark each object as: exact migration result, later manual change, later migration from another branch, or unresolved.
5. Only then build a disposable PostgreSQL 17 fixture. Supabase-specific auth/storage objects should be minimal test shims, not fake production objects.
6. Apply only a future, reviewed Pixel-specific migration to that fixture and run the database/RLS/concurrency suite.

## 7. Verification status

- Repository file tree and current main migration files were inspected read-only.
- Relevant migration SQL and diagnostic SQL were read.
- No live database was queried during this repository-only audit.
- No sanitized schema dump was generated.
- No PostgreSQL container was started.
- No SQL migration or production write was performed.
- No provider, payment, or budget action occurred.
- No deployment or merge occurred.

**Decision:** do not claim a faithful PostgreSQL baseline yet. The safe next task is to capture and reconcile the complete read-only schema metadata, then construct the disposable fixture from verified evidence.
