# PWA Studio — migration history and Storage policy audit
Date: 2026-11-30
Status: read-only verification. No SQL writes or Storage changes.

## Findings

### 1. Migration history is not available in the expected location
A read-only catalog check returned:
- `to_regclass('supabase_migrations.schema_migrations') = NULL`
- `to_regclass('public.generation_jobs') = NULL`

This means the standard Supabase CLI migration history table was not found at that expected name in this project. It is not safe to infer which repository SQL files were applied based on filenames or assume the database is a clean install. The live schema must be treated as the source of truth until a migration baseline is explicitly reconciled.

### 2. Main branch has duplicate migration version 0005
The main branch contains both:
- `supabase/migrations/0005_cloud_projects_and_storage.sql`
- `supabase/migrations/0005_moderation_admin.sql`

A migration runner that uses the numeric prefix as a unique version cannot safely distinguish these two files. Before adopting CLI migrations, create a canonical ordered migration history and resolve the duplicate version identifiers without replaying DDL against production.

The generator branch renames the moderation migration to `0012_moderation_admin.sql`, but that alone does not establish that the live database has a matching recorded migration history.

### 3. Live Storage state
Both buckets are private:
- `studio-media`: 100 MiB object limit; image, audio and video MIME allowlist.
- `studio-exports`: 1 GiB object limit; MP4/QuickTime, MP3/WAV and SRT allowlist.

The live `storage.objects` policies currently allow authenticated users to read, insert, update and delete only objects in `studio-media` whose first path folder equals their own Auth UUID.

There are no matching authenticated user policies for `studio-exports` in the inspected policy set. This is stricter than repository migration `0002_storage_and_moderation.sql`, which grants authenticated users owner-folder access to both `studio-media` and `studio-exports`.

Do not copy the broad `studio-exports` policy from the old migration into production without an explicit product/security decision. The current no-client-policy posture may be intentional: exports can be delivered by a server-side authorization flow with short-lived signed URLs.

### 4. Live public tables
The live public schema includes:
`admin_audit_log`, `ai_usage`, `assistant_conversations`, `assistant_messages`, `characters`, `conversation_threads`, `direct_messages`, `kati_realtime_voice_usage`, `media_assets`, `profiles`, `projects`, `scenes`, `studio_prompts`, `user_blocks`, `user_notifications`, `user_profiles`, `user_reports`, `user_suspensions`, `voice_profiles`.

This is not identical to the set created by the earliest repository migration. Avoid resetting or recreating the schema from the repository's initial migration.

## Recommended next implementation step

Create a schema reconciliation package (documentation + reviewed SQL draft) that:
1. Records the exact live schema, constraints, indexes, RLS policies, Storage buckets and object policies.
2. Establishes a canonical migration ledger after confirming the project's actual migration workflow.
3. Uses a uniquely versioned migration sequence.
4. Adds generation job and media metadata fields additively, preserving the existing `media_assets` table and legacy fields.
5. Keeps both Storage buckets private; preserve owner-only client access to `studio-media`, and keep `studio-exports` server-mediated until a dedicated access review approves otherwise.
6. Includes verification SQL and rollback notes before any production execution.

## Explicit non-actions

No migration was applied, no table/policy/bucket was modified, no Storage object was read or changed, no user project or media was deleted, and no Render deployment or paid provider call was made.
