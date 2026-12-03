# Live schema provenance — read-only follow-up
Date: 2026-12-03
Target: Supabase project `kpfhliahuhdwskldilrl` only.
Scope: repository migration source comparison and read-only PostgreSQL catalog metadata. No application rows, secrets, or tokens were read.

## Executive finding

The live schema is not a clean application of the migrations currently in `main`, nor does it match the generator candidate migration chain. Several live objects have plausible source migrations on feature branches, but the live definitions are only partial matches or materially different. The exact operator/deployment history remains unknown.

**Migration execution remains blocked.** Do not replay, rename, squash, or auto-repair migrations based on this report.

## Object-level provenance matrix

| Live object | Live metadata observed | Repository source evidence | Assessment |
|---|---|---|---|
| `public.projects` | Present; owner FK; project_type default is `video`; title has no default in current metadata | `main:supabase/migrations/0005_cloud_projects_and_storage.sql` creates projects, but declares title default `Новый проект`, description NOT NULL/default empty, project_type default `movie` | **Partial drift.** Strong source candidate, not an exact schema match. |
| `public.scenes` | Present; project_id and owner_id FKs; scene_number/script/visual_prompt/duration/settings | No matching `CREATE TABLE public.scenes` found in the inspected main migration set or the inspected candidate migration excerpts | **Unattributed.** Could be manual SQL or another branch/history; do not assume. |
| `public.characters` | Present; owner FK; reference_data JSONB; no live rows | Feature branch `feature/character-library-foundation`, migration `0012_character_library_media_links.sql`, creates this shape | **Strong structural match** to feature-branch migration 0012; application provenance still unproven. |
| `public.media_assets` | Present; columns include file_name, file_type, storage_path, metadata, project_id; no `character_id` in current live column list | Feature branch migration 0012 creates this older metadata shape and adds `character_id`. Generator branch migration 0013 instead defines a different shape with generation_job_id, kind, bucket_id, object_path, mime_type and file_size_bytes | **Material conflict.** Live resembles the 0012 foundation but lacks its character_id addition; it does not match generator migration 0013. Do not apply either chain blindly. |
| `public.studio_prompts` | Present; owner/title/content/category | No corresponding create-table migration identified in the inspected 12-file main history | **Unattributed.** |
| `public.voice_profiles` | Present; owner/name/language/voice_type/settings | No corresponding create-table migration identified in the inspected main history or inspected Kati migration branches | **Unattributed.** |
| `public.kati_realtime_voice_usage` | Present; one-row-per-user primary key with hourly/daily session counters | No corresponding create-table migration identified in the inspected main history or inspected Kati branch migration trees | **Unattributed.** |

## Additional verified metadata

- All 19 live `public` tables have RLS enabled (prior read-only snapshot).
- The read-only trigger catalogue query found three non-internal table triggers:
  - `assistant_messages` → `touch_assistant_conversation_updated_at()`
  - `user_profiles` → `enforce_unique_user_profile_display_name()`
  - no table triggers were observed on `projects`, `scenes`, `media_assets`, `characters`, `studio_prompts`, `voice_profiles`, or `kati_realtime_voice_usage`.
- The generator candidate migration `0013_generation_jobs_and_assets.sql` is not a safe schema baseline: its `media_assets` definition conflicts with the live table's column contract. It also creates a generation_jobs table not present in the current live table inventory.
- Feature-branch migrations are proposals/source artifacts, not evidence that they were applied to the target Supabase project.
- Table row counts and metadata were used only as structural context; no user content was queried.

## Required next steps

1. Obtain a complete schema-only export or equivalent catalog snapshot for the target project: columns, defaults, nullability, constraints, indexes, RLS policies, grants, functions, triggers, and Storage policies.
2. Search every candidate branch and historical PR for the exact definitions of `scenes`, `studio_prompts`, `voice_profiles`, and `kati_realtime_voice_usage`; identify exact commit SHAs and migration files.
3. Compare the live `projects` and `media_assets` definitions with each candidate migration statement-by-statement.
4. Establish the actual deployment provenance with project owner/operator records if available; the empty Supabase migration listing does not prove that no manual SQL was applied.
5. Only then design a sanitized baseline for a disposable PostgreSQL 17 database and run schema/behavior tests there.

## Safety boundary

No SQL writes, DDL, DML, migration execution/repair, Storage changes, Auth settings, secret reads, provider calls, Render changes, deployment, or merge were performed.


## Follow-up: PR and live constraint/policy comparison

A further source pass inspected PR #1's SQL migration filenames/content (the older `audit/full-project-review` branch), PR #7's character-library migrations, PR #39's separate character-library proposal, and live catalog constraints/policies.

### More precise findings

- **Live `characters`** exactly matches the core columns in PR #7 migration `0012_character_library_media_links.sql` (id, owner_id, name, description, avatar_url, reference_data, created_at). Its live constraints are only PK and owner FK. The migration would additionally add `media_assets.character_id`, composite owner-safe FK, index, grants and owner policies. **Live media_assets has no character_id and no composite character FK**, so the live database is not at the complete post-0012 state.
- **Live `media_assets`** matches the older 0012 shape (file_name, file_type, storage_path, metadata) but not the newer generator migration 0013 shape (kind, bucket_id, object_path, mime_type, file_size_bytes, generation_job_id). This confirms two incompatible contracts coexist in candidate branches.
- **PR #39** migration `0022_character_library.sql` creates `studio_characters` and `studio_character_references`, not the live `characters` table. Treat it as a separate/legacy design, not the source for the live character table.
- **Live `projects`** has owner FK and PK only; its owner policies are duplicated: `Users manage own studio projects` and `projects_owner`. The live default `project_type='video'` differs from the main/PR #1 migration `0005_cloud_projects_and_storage.sql` default `movie`.
- **Live `scenes`** has PK, project FK with cascade, owner FK, and one owner-only ALL policy. No matching table-creation statement was found in the inspected migration files; PR #1 includes later scene-generation RPC migrations that reference scene records, but that does not establish who created the table.
- **Live `studio_prompts`** and **`voice_profiles`** each have PK, owner FK and an owner-only ALL policy. No creation migration was found in the inspected main, PR #1, PR #7, PR #39 or Kati/TTS branch material reviewed so far.
- **Live `kati_realtime_voice_usage`** has PK on user_id, user FK, non-negative hourly/daily counters and no direct authenticated policy. Its exact creation source remains unidentified.
- PR #7 is a very large stacked feature PR with many later migrations (0012–0028); it is not a safe source bundle. Only its individual migration definitions are useful for provenance comparison.
- The live catalog confirms RLS owner policies on projects, scenes, media_assets, characters, studio_prompts and voice_profiles. No policy was returned for kati_realtime_voice_usage, consistent with its service-only access posture in the earlier grant review.

### Updated disposition

The likely historical path for `characters` and the legacy metadata shape of `media_assets` is the PR #7 migration 0012 family, but the live state is incomplete relative to that migration. The separate PR #39 `studio_characters` design must not be layered on top. The live `scenes`, `studio_prompts`, `voice_profiles`, and `kati_realtime_voice_usage` objects remain unattributed.

The next safe deliverable is a sanitized, reproducible catalog snapshot and disposable-database fixture. Do not apply PR #7 migrations, PR #39 migrations, or any candidate chain to the live Supabase project.
