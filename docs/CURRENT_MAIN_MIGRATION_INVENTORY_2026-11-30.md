# Current-main Supabase migration inventory and rollout gate
Date: 2026-11-30

## Scope and evidence boundary

This is a source-code inventory of migration files inspected on the GitHub `main` ref. It is **not** a live Supabase schema report and does not prove which SQL files were applied in any project.

The exact target Supabase project, its `supabase_migrations.schema_migrations` history, live table definitions, grants, RLS policies and Storage bucket settings have not been queried in this work. No SQL was run and no database was changed.

## Migration files directly inspected

| File | Source blob SHA (short) | Purpose / observed effect |
|---|---|---|
| `0001_initial_schema.sql` | `b6af66802c1d` | Creates `profiles`, `studio_projects`, `studio_characters`, `studio_scenes`, `studio_media`; uses `user_id` ownership; enables RLS and owner policies. |
| `0002_storage_and_moderation.sql` | `c863ca86d98c` | Configures private `studio-media` and `studio-exports` buckets; creates owner-folder Storage policies for both. |
| `0003_ai_usage_metering.sql` | `c987c72a220b` | Creates private `ai_usage` telemetry; explicitly states this is metering, not credit debits. |
| `0004_assistant_chat_history.sql` | `8e80b754bafe` | Creates owner-scoped `assistant_conversations` and `assistant_messages`, RLS and update trigger. |
| `0005_cloud_projects_and_storage.sql` | `5e627c595aaf` | Creates separate `projects` table using `owner_id`; upserts `studio-media` bucket with 100 MiB limit and a different MIME list; recreates Storage policies for `studio-media`. |
| `0005_moderation_admin.sql` | `7ad38332c188` | Creates reports, suspensions and admin audit log; server-only moderation/audit writes. |

The repository's migration directory has a known duplicate numeric prefix: two distinct files both start with `0005_`. The automated inventory guard added with this document asserts that this known collision is explicit and that no new numbered-prefix collision is introduced. This guard does not decide which migration ran first or whether either ran.

The full directory listing and every migration after these inspected files still need to be reconciled from the exact current-main tree and the target project's applied migration history before rollout. Do not infer that the inspected list is the complete live history.

## Concrete source-level risks

### 1. Duplicate migration version

Both `0005_*.sql` files are distinct schema changes. A migration runner that uses the numeric prefix as its version key may reject, skip or ambiguously order one of them. A manually applied SQL Editor workflow may have applied both, one, or neither. The filenames alone do not answer that question.

**Rule:** never rename or rewrite a migration that may already have been applied. Do not create another `0005` file. First inspect the exact target project's migration history and schema read-only.

### 2. Two project/character ownership models

`0001_initial_schema.sql` defines `studio_projects` and `studio_characters` with `user_id`. `0005_cloud_projects_and_storage.sql` separately creates `public.projects` with `owner_id`. These are different tables and must not be conflated.

The later candidate character-library migration expects `owner_id` on the existing `studio_characters` table. `CREATE TABLE IF NOT EXISTS` cannot add that missing column to a table that already exists. That candidate migration is blocked until a forward-only, data-preserving reconciliation is designed against the actual schema.

### 3. Storage policy and bucket configuration overlap

`0002_storage_and_moderation.sql` creates policies named `Users read own studio media`, `Users upload own studio media`, `Users update own studio media`, and `Users delete own studio media` for both `studio-media` and `studio-exports`.

`0005_cloud_projects_and_storage.sql` drops and recreates those same policy names with predicates limited to `bucket_id = 'studio-media'`. If both files are applied in that order, the recreated policies no longer cover `studio-exports`. The later file also upserts `studio-media` with a 100 MiB limit, whereas the earlier file configures 250 MiB, and changes the MIME allowlist. This is a source-level interaction, not confirmation of the live bucket state.

**Rule:** before any Storage rollout, read the actual bucket settings and all policies from the intended project. Design one explicit policy per bucket and operation, then test both an owner and a different user in isolated staging.

### 4. Telemetry is not the customer wallet

`0003_ai_usage_metering.sql` records provider/model/token/cost telemetry. Its own comment says it does not debit credits. It must not be treated as the customer credit ledger, provider exposure reservation, payment record, refund record or creator payout ledger.

## Required read-only inventory before migration design

1. Confirm the exact Supabase project ref/URL with the owner without exposing credentials.
2. Read the applied migration history from that project; do not run migration SQL.
3. Export table/column definitions for `studio_projects`, `studio_characters`, `projects`, media, generation, wallet and community structures.
4. Export RLS enabled state, policies, table grants, function definitions and execute grants.
5. Export Storage bucket IDs, privacy flags, file-size/MIME settings and all `storage.objects` policies.
6. Compare the live state with every migration in the exact current-main tree and mark each as applied, partially applied, absent or drifted.
7. Only then draft a forward-only additive repair migration and test it on a disposable database populated with representative old rows.

## Safe rollout rules

- No destructive drop/rename/recreate of user tables, policies, buckets or objects as a shortcut.
- No migration based only on branch docs or assumptions about the production database.
- Preserve all existing projects, characters, scenes, media, prompts, audio and video.
- Add compatibility columns/backfills only after actual live schema and row-shape inspection.
- Keep the existing private baseline until two-account RLS and Storage tests pass.
- Test both empty and populated disposable databases, repeated application/idempotency, and rollback/forward-repair procedure.
- Never run the migration against production as part of this audit.

## Current status

- Source files above inspected from GitHub `main`.
- Duplicate `0005` collision confirmed in source.
- Storage policy/bucket overlap identified from SQL source.
- Static migration inventory guard added to the isolated integration branch.
- No target Supabase project was queried; live applied history and live schema remain unknown.
- No migration, SQL, Storage, production configuration or user data was changed.
