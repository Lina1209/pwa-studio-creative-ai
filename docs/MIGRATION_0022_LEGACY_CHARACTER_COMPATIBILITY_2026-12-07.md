# Migration 0022 legacy character compatibility

Status: candidate fix; not applied to any Supabase project.

## Problem

Migration 0001 creates `public.studio_characters` with the legacy ownership
column `user_id` and legacy fields such as `project_id`,
`reference_image_path`, and `voice_settings`.

Migration 0022 previously used `CREATE TABLE IF NOT EXISTS` with a newer
shape containing `owner_id` and `updated_at`, then immediately created an
index on those columns. On a database where 0001 already created the table,
the create statement is a no-op and the index fails because the columns do
not exist.

## Candidate correction

The updated 0022 remains additive and re-runnable:

1. Creates the newer table shape when it does not exist.
2. Adds `owner_id`, `appearance_notes`, `is_archived`, and `updated_at`
   when upgrading the legacy 0001 table.
3. Backfills null `owner_id` values from `user_id`.
4. Stops with an explicit exception if ownership cannot be recovered.
5. Enforces `owner_id NOT NULL` and adds an owner FK only if an equivalent
   FK is not already present.
6. Keeps legacy columns, rows, and the old `user_id`-based RLS policy intact.
7. Creates the owner index only after the required columns exist.

No rows are deleted, no storage objects are touched, and no policy is broadened.

## Validation and rollout guardrails

- The accompanying Python regression test checks the migration's compatibility
  contract statically. It is not a substitute for executing SQL.
- Before any real application, run the full ordered migration set against a
  disposable PostgreSQL/Supabase database with the same baseline objects and
  roles. Verify both the fresh-chain path and the legacy-table upgrade path.
- Inspect the actual target project's `studio_characters` columns, constraints,
  row counts, and RLS policies first. Do not assume the remote migration history.
- This repository has historically documented manual SQL Editor application;
  do not assume Supabase CLI migration history is initialized.
- Never run `supabase db reset --linked` or any destructive reset against the
  primary project.
- Do not apply this candidate to the primary Supabase project until the
  disposable-database tests pass and the target schema is re-inspected.

## Known distinction

The current backend character API uses the separate canonical
`public.characters` and `public.character_media_references` tables from
migration 0023. This correction addresses the older `studio_characters`
conflict in 0022; it does not replace 0023 or prove that the live canonical
character schema is ready.
