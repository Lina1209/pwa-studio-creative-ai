# Generation jobs schema and relationship audit — 2026-12-05

## Scope and safety

Repository-only inspection on the reconciliation branch stack. No Supabase project was queried or modified in this step. No migration was applied, no provider was called, and no deployment or merge was performed. The designated production project had previously been inspected read-only and `public.generation_jobs` was absent at that time; the Mirror project remains out of scope.

## Confirmed repository contract

The current canonical candidate is already present as `supabase/migrations/0013_generation_jobs_and_assets.sql` on the reconciliation branch stack. It creates:

- `public.generation_jobs`: UUID primary key; `owner_id` FK to `auth.users`; optional `project_id` FK to `public.projects`; `scene_id text`; kind/status checks; prompt/settings; estimated and actual USD costs; confirmation fields; provider job ID; error fields; timestamps.
- `public.media_assets`: UUID primary key; owner FK; optional project FK; optional generation-job FK; media kind; private bucket/object metadata; MIME/size/dimensions/duration; metadata JSONB.

The live generator service contract aligns with those names and most columns: `create_generation_job`, list/get/confirm/cancel use `generation_jobs`; it writes `owner_id, project_id, scene_id, kind, status, prompt, settings, estimated_cost_usd, currency, confirmation_required, confirmed_at` and reads `actual_cost_usd, created_at, updated_at, completed_at, error_code, error_message`. The migration supplies all of these.

## Relationship findings

1. **Projects:** the generator service explicitly verifies that a supplied `project_id` belongs to the requesting owner by querying `public.projects(id, owner_id)`. Migration 0013 points to this newer `projects` table. This is distinct from the legacy `studio_projects` table created in migration 0001; do not silently substitute one for the other.
2. **Scenes:** migration 0001 creates legacy `studio_scenes` with UUID IDs and a `studio_projects` parent. The newer `projects` model stores project data/settings and this migration deliberately uses `scene_id text`, not a FK to legacy `studio_scenes`. This permits nested scene identifiers but does not provide relational integrity. Do not convert it to a UUID FK until the current Mini Cinema scene persistence model is confirmed.
3. **Media:** migration 0013 creates a separate `media_assets` metadata table linked to `generation_jobs` and `projects`. Migration 0001 also has legacy `studio_media`, while migration 0005 establishes private `studio-media` object storage. These are different layers/tables; do not rename or merge them during reconciliation work.
4. **Ownership consistency:** the current FKs verify that referenced project/job rows exist, but they do not enforce that a referenced project or generation job has the same `owner_id` as the media-asset row. The generator API checks project ownership on job creation, but the database contract itself does not encode composite owner-scoped references. Before treating `media_assets` as a trusted cross-module join surface, add and test owner-consistent composite uniqueness/FKs (or an equivalent trigger/RPC invariant) in a separately reviewed migration.
5. **Scene ownership:** because `scene_id` is free text and no canonical scenes table for the newer `projects` model was found in the inspected migration chain, scene ownership/integrity remains application-level and unresolved.

## Migration-chain / test coverage gap

- Migrations 0015–0017 create quote uniqueness indexes against `generation_jobs.settings`; 0018–0019 quota/quote RPCs query and reference `generation_jobs`; 0020 and later cleanup functions reference it as well. Therefore migration 0013 is a prerequisite for this chain.
- The existing PostgreSQL quota integration workflow creates a **minimal hand-written** `generation_jobs` fixture and applies only migrations 0018 and 0019. It does not apply migration 0013, so it cannot prove that the canonical job/media schema, project FK, RLS policies, grants, or constraints work from a clean database.
- The existing PostgREST reconciliation integration test likewise uses a disposable fixture and validates the JSONB OR filter, not the complete canonical migration chain or live Supabase schema.
- A migration file in Git does not mean it has been applied to the connected Supabase project. Production absence of `public.generation_jobs` remains a deployment/schema blocker until verified through the migration history and read-only catalog inspection after an explicitly approved change.

## Recommended next implementation (isolated CI only)

1. Add a disposable PostgreSQL workflow that creates Supabase-like `auth.users`, `auth.uid()`, roles, and a minimal `public.projects` fixture, then applies migration 0013 exactly as committed.
2. Verify all expected columns, checks, indexes, FKs, RLS enabled state, authenticated owner isolation, and private object-path guard on `media_assets`.
3. Add negative tests for cross-owner project/job references. Decide whether composite FKs or a narrowly scoped SECURITY DEFINER RPC is the correct enforcement mechanism; do not weaken the existing RLS policy.
4. Apply subsequent generation migrations in order in the same disposable database and run their existing integration tests against the canonical schema rather than a manually simplified `generation_jobs` table.
5. Only after CI passes, review a production migration plan and obtain explicit approval before any Supabase SQL execution. No production migration is authorized by this document.

## Status

- Canonical candidate schema identified: **present in repository**.
- Generator column contract: **matches migration 0013 by static inspection**.
- Project relation: **partially enforced by API; database owner-consistency gap**.
- Scene relation: **unresolved by design; legacy scene table is not a safe FK target**.
- Media relation: **present; cross-owner reference integrity needs tests/decision**.
- Clean-install migration-chain test: **not yet implemented**.
- Production compatibility: **blocked; migration 0013 is not confirmed applied and live table was previously absent**.
