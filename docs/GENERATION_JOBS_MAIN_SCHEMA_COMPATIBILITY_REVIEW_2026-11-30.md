# Generation jobs: compatibility review against current main
Date: 2026-11-30

## Decision

A small first-generation-job schema proposal has been drafted against current main. It is deliberately stored under `supabase/proposals/`, not `supabase/migrations/`. It is NOT applied, not production-ready, and must not be run against the live Supabase project.

Proposal files:
- `supabase/proposals/0012_generation_jobs_and_outbox.sql`
- `supabase/proposals/tests/0012_generation_jobs_and_outbox_invariants.sql`

## Current schema facts used

The current mainline project migration is `supabase/migrations/0005_cloud_projects_and_storage.sql`. It defines `public.projects` with:
- `id uuid primary key default gen_random_uuid()`
- `owner_id uuid not null references auth.users(id) on delete cascade`
- `title`, `description`, `project_type`, `status`, `settings jsonb`, `created_at`, `updated_at`
- owner-scoped RLS policy and authenticated CRUD grants.

The production schema audit also observed the live `public.projects` table and `owner_id` UUID relationship. The current production audit observed `public.scenes` with `project_id` and `owner_id`; it did not establish that legacy `studio_projects`, `studio_scenes`, or `studio_media` exist. The live `media_assets` schema is separately documented and uses `owner_id` / `project_id`.

Current main's migration namespace already uses:
- `0005_moderation_admin.sql`
- `0006_notifications.sql`
- `0007_direct_messages.sql`
- `0008_user_blocks.sql`
- `0009_user_profiles.sql`
- `0010_unique_profile_display_names.sql`
- `0011_allow_direct_message_notifications.sql`

Therefore the proposal uses the next mainline number `0012`, but remains outside the executable migration directory. It does not copy PR #2's colliding `0009`, `0010`, `0011`, `0012` migration filenames.

## Why the PR #2 scene migration is not compatible

PR #2's `0011_link_generation_jobs_to_movie_scenes.sql` requires:
- `public.studio_projects`
- `public.studio_scenes`
- `public.studio_media`
- scene/media `user_id` columns and legacy relationships.

That is not the confirmed current-main/live contract. Current project and media ownership is expressed through `owner_id`, and the current media table is `media_assets`. The proposal therefore does NOT import PR #2's scene-link migration or scene RPC.

The first tranche only optionally associates a generation job with `public.projects` using an owner-bound composite foreign key. It does not add scene linkage. A later scene integration must first verify the exact current `public.scenes` column types, constraints, existing owner mismatches and project ownership. It should use a compatible owner-bound FK or trusted backend validation, not rename the current tables to match the old branch.

## Proposal contents

The SQL proposal contains:
1. Preconditions that verify `public.projects.id` and `owner_id` are UUIDs and `owner_id` is NOT NULL.
2. A composite unique key on `projects(id, owner_id)` to make ownership part of the FK.
3. `generation_jobs` with owner, optional project, bounded job type/provider/model, queued/terminal states, per-user idempotency, SHA-256 request hash and bounded object snapshot.
4. A composite project-owner FK, setting only `project_id` null when a project is deleted.
5. `outbox_events` with one created event per job, private to the trusted backend.
6. A service-role-only SECURITY DEFINER RPC that atomically inserts the job and outbox event, returns the original on an identical retry, and rejects reuse of an idempotency key for changed request parameters.
7. RLS and grants: authenticated users can read only their own jobs; no authenticated writes; outbox is backend-only.

This is intentionally only an admission record and transactional outbox. It does NOT add:
- worker lease/claim lifecycle;
- provider operation journal or provider adapters;
- pricing, credits, wallet, holds or settlement;
- plan quotas or budgets;
- Storage writes, media asset insertion or signed URLs;
- frontend controls or generation endpoints;
- payments.

## Disposable test proposal

`supabase/proposals/tests/0012_generation_jobs_and_outbox_invariants.sql` runs in a transaction and rolls back. It requires two disposable `auth.users` fixtures and checks:
- one new job and one event on first admission;
- identical replay returns the same job/event and `created=false`;
- exactly one creation event exists;
- changed request under the same idempotency key is rejected;
- attaching another user's project is rejected by the composite FK.

This test has NOT been run. It is not a substitute for full PostgreSQL 17 CI, RLS role tests, concurrent transaction tests, migration upgrade tests or Supabase Storage integration.

## Required gates before moving into supabase/migrations

1. Obtain a fresh, read-only schema snapshot from the actual connected project and confirm `projects`, `scenes`, `auth.users`, RLS, grants and existing constraints.
2. Confirm no partial `generation_jobs` or `outbox_events` tables exist.
3. Build a disposable Supabase-compatible PostgreSQL 17 baseline from current main's actual migration history. The production migration ledger was not found, so do not infer applied state from filenames.
4. Apply the proposal only in that disposable environment.
5. Add tests for RLS visibility, service-role-only RPC, cross-user read denial, concurrent idempotent requests, transaction rollback, deletion behavior and upgrade from the current schema.
6. Inspect generated SQL plans, indexes, grants and function ownership.
7. Obtain explicit review and approval before promoting this proposal into the executable migration directory.
8. Keep the generator API, worker, provider registry, pricing catalog and payments disabled until their own contracts and safety tests are complete.

## Safety status

No production SQL was executed. No Supabase project or Storage object was changed. No Render configuration, secret, deployment or provider call was changed or made. No user media or project rows were written. No PR was merged.
