# Supabase migration inventory and order audit — 2026-12-07

## Scope and safety

This is a source-code review of SQL files in the repository, not a report of migrations applied to the live Supabase project. No SQL was executed against Supabase, no data was changed, and no production or Mirror project was accessed for writes.

The current integration workflow exercises only this targeted path:

`0001 -> 0005_cloud_projects_and_storage -> 0013_generation_jobs_and_assets -> 0022 -> 0023 -> 0024`

It does **not** execute the entire migration inventory. Passing that workflow proves only the tested path on its disposable PostgreSQL fixture.

## Inventory and intended order on the PR #205 head

The PR #205 branch contains these ordered migration filenames:

1. `0001_initial_schema.sql`
2. `0002_storage_and_moderation.sql`
3. `0003_ai_usage_metering.sql`
4. `0004_assistant_chat_history.sql`
5. `0005_cloud_projects_and_storage.sql`
6. `0006_notifications.sql`
7. `0007_direct_messages.sql`
8. `0008_user_blocks.sql`
9. `0009_user_profiles.sql`
10. `0010_unique_profile_display_names.sql`
11. `0011_allow_direct_message_notifications.sql`
12. `0012_moderation_admin.sql`
13. `0013_generation_jobs_and_assets.sql`
14. `0014_guest_chat_rate_limits.sql`
15. `0015_generation_quote_idempotency.sql`
16. `0016_image_quote_idempotency.sql`
17. `0017_video_quote_idempotency.sql`
18. `0018_atomic_image_quota_reservations.sql`
19. `0019_image_favorites.sql`
20. `0020_personal_image_collections.sql`
21. `0021_image_version_history.sql`
22. `0022_character_library.sql`
23. `0023_canonical_character_library.sql`
24. `0024_media_assets_canonical_write_contract.sql`

### Duplicate numeric prefix found on main

At the time of this audit, `main` still contains both `0005_cloud_projects_and_storage.sql` and `0005_moderation_admin.sql`. On the PR #205 branch, the latter has been renamed to `0012_moderation_admin.sql` (same content blob), resolving the duplicate prefix in that branch. The rename is not yet present on `main`; do not infer that the main branch is already clean.

The PR branch is based on `fix/movie-cloud-post-await-account-guard-2026-12-07`, not directly on `main`. Before any release, review the full branch/PR lineage and ensure the rename reaches the intended release branch exactly once.

## Dependency map

- `0001`: creates Auth-linked profiles and legacy `studio_projects`, `studio_characters`, `studio_scenes`, `studio_media`; enables RLS and owner policies. `0022` depends on the legacy `studio_characters.user_id` shape.
- `0002`: creates/updates private Storage buckets and Storage object policies. Requires Supabase Storage schema/roles to exist.
- `0003`: creates server-only `ai_usage`; depends on `auth.users`.
- `0004`: creates assistant conversation/message tables and policies; depends on `auth.users`.
- `0005_cloud_projects_and_storage`: creates `projects` and configures `studio-media`; requires Auth and Storage. It replaces the named Storage policies created by `0002` with policies scoped only to `studio-media`. Confirm that `studio-exports` is intentionally server-only after this point.
- `0006`: creates `user_notifications`; depends on `auth.users`.
- `0007`: creates conversation threads and direct messages; depends on `auth.users`.
- `0008`: creates user blocks; depends on `auth.users`.
- `0009`: creates public community profiles; depends on `auth.users`.
- `0010`: adds a unique display-name trigger to `user_profiles`; depends on `0009`.
- `0011`: extends the notification type constraint; depends on `0006`.
- `0012`: creates moderation reports, suspensions and append-only admin audit log; depends on `auth.users`.
- `0013`: creates generation jobs and the legacy-shaped `media_assets`; depends on `projects` from `0005`, Auth and Storage. Later media/character migrations depend on these tables.
- `0014`: creates guest chat rate-limit table and a server-only reservation function; depends on `auth.users`.
- `0015`–`0017`: progressively replace the same partial unique index to extend quote-idempotency to speech/music, then images, then video; depend on `generation_jobs` from `0013`. Preserve this order.
- `0018`: creates image quota reservations and a server-only atomic reservation function; depends on `auth.users`.
- `0019`: creates favorites referencing `media_assets`; depends on `0013`.
- `0020`: creates collections and collection items referencing `media_assets`; depends on `0013`.
- `0021`: creates image version groups/versions referencing `media_assets`; depends on `0013`.
- `0022`: evolves legacy `studio_characters`, adds synchronized `owner_id`/legacy `user_id` behavior, and creates legacy character references; depends on `0001` and `0013`.
- `0023`: creates canonical `characters`, canonical character references, and adds canonical aliases to `media_assets`; depends on `0013` and `0022`'s character concepts.
- `0024`: enforces NOT NULL on canonical media columns and relaxes legacy generator columns; depends on the alias/backfill work in `0023`.

## Security and compatibility observations requiring follow-up

These are source-level findings, not proof of exploitability in the deployed app. Validate against the exact live grants, policies, triggers and API usage before changing anything.

1. **Generation job client write surface:** `0013` grants authenticated users SELECT/INSERT/UPDATE/DELETE on `generation_jobs` and gives them an owner-wide `FOR ALL` RLS policy. This may allow a client to alter its own job status, confirmation fields, provider metadata or cost fields. Confirm whether direct client writes are intended; if the API is meant to be the sole authority, narrow grants/policies in a separate reviewed migration.
2. **Media metadata client write surface:** `0013` grants authenticated CRUD on `media_assets` and installs an owner-wide policy with an additional bucket/path check. `0023` and `0024` do not remove that grant or policy. If canonical media metadata must be server-managed, add a deliberate migration to revoke client writes and keep owner-scoped server access; do not assume that the later comments/no-new-policies remove an existing policy.
3. **Moderation report insert columns:** `0012` grants authenticated INSERT on all columns of `user_reports`, while its insert policy checks only `reporter_user_id`. The table comment says review fields are server-managed, but the SQL does not restrict insertable columns or sanitize `status`, `moderator_note`, `reviewed_by`, and `reviewed_at`. Verify the API does not rely on clients being unable to submit these fields; consider column-level grants or a safe insert function.
4. **Storage policy transition:** `0002` initially defines the named policies for both `studio-media` and `studio-exports`; `0005_cloud_projects_and_storage` drops/recreates those same policy names for `studio-media` only. Confirm the intended post-`0005` access model for exports.
5. **Legacy and canonical character tables:** `0022` evolves `studio_characters`; `0023` creates a separate canonical `characters` table. They are distinct stores. The migrations do not themselves establish a full data-copy/synchronization path between all legacy character records and canonical records. Preserve both until an explicit reconciliation plan proves it is safe.
6. **Media aliases:** `0013` creates `mime_type/object_path`; `0023` adds and backfills `file_name/file_type/storage_path`; `0024` enforces the canonical columns. The backfill logic must be tested with representative legacy rows, including empty paths and malformed/partial metadata, before production rollout.
7. **Quota retention:** `0018` counts reservations from the last 24 hours but defines no retention/cleanup job. Old rows do not affect the rolling count, but storage growth should be monitored and a safe retention policy considered.
8. **Manual history ambiguity:** the repository describes SQL Editor/manual application, and the live migration history could not be verified through the available connector. A filename order is not proof that the same order was applied to the primary project.

## Required next validation before any production migration

1. Build a disposable PostgreSQL/Supabase-compatible fixture that executes the full ordered sequence `0001`–`0024`, including the Storage/Auth bootstrap and the two migrations that were previously both numbered `0005` before the rename.
2. Seed representative rows before the migrations that evolve them: legacy characters, legacy media assets, reports, generation jobs, projects, and notification records. Assert preservation and the intended access model.
3. Add negative tests for cross-owner reads/writes, client attempts to mutate generation job financial/status fields, client attempts to insert privileged moderation fields, and Storage export access after `0005`.
4. Inspect the actual primary Supabase schema and migration history read-only, compare every column, constraint, index, trigger, grant and RLS policy with the tested target.
5. Back up and obtain explicit approval before any production DDL. Never run a remote reset or destructive migration.

## Current decision

Keep PR #205 in Draft. The targeted integration path and backend unit tests pass on its exact HEAD, but the full migration sequence, live history and the security observations above are not yet cleared for production.
