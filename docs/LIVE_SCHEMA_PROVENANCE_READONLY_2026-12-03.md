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
