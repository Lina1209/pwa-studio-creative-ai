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
4. **Ownership consistency:** the current FKs verify that referenced project/job rows exist, but they do not enforce that a referenced project or generation job has the same `owner_id` as the media-asset row. The generator API checks project ownership on job creation, but the database contract itself does not encode composite owner-scoped references. Migration 0025 now adds owner-consistent composite uniqueness/FKs, with a preflight that aborts rather than silently rewriting any cross-owner rows. Disposable PostgreSQL tests cover same-owner success, cross-owner rejection, and selected-column `SET NULL` delete behavior.
5. **Scene ownership:** because `scene_id` is free text and no canonical scenes table for the newer `projects` model was found in the inspected migration chain, scene ownership/integrity remains application-level and unresolved.

## Migration-chain / test coverage gap

- Migrations 0015–0017 create quote uniqueness indexes against `generation_jobs.settings`; 0018–0019 quota/quote RPCs query and reference `generation_jobs`; 0020 and later cleanup functions reference it as well. Therefore migration 0013 is a prerequisite for this chain.
- The existing PostgreSQL quota integration workflow creates a **minimal hand-written** `generation_jobs` fixture and applies only migrations 0018 and 0019. It does not apply migration 0013, so it cannot prove that the canonical job/media schema, project FK, RLS policies, grants, or constraints work from a clean database.
- The existing PostgREST reconciliation integration test likewise uses a disposable fixture and validates the JSONB OR filter, not the complete canonical migration chain or live Supabase schema.
- A migration file in Git does not mean it has been applied to the connected Supabase project. Production absence of `public.generation_jobs` remains a deployment/schema blocker until verified through the migration history and read-only catalog inspection after an explicitly approved change.

## Disposable PostgreSQL CI results

- Workflow applies canonical migration 0013, then every subsequent migration file currently present in the repository (0014–0020 and 0023–0025) in numeric order. There are no migration files numbered 0021 or 0022 in this branch.
- The fixture creates Supabase-like auth roles/functions and a minimal `public.projects` prerequisite. This is a generation-schema dependency-chain test, **not** a clean replay of the entire historical 0001–0012 application schema.
- Latest verified PR #174 head `8f1a5e1f7b64405bda5095723f7181d5399ae44f`: backend unit tests **PASS**; PostgreSQL 16 generation schema integration **PASS**, including migration application and owner/RLS/delete assertions.
- Tests cover expected columns, RLS, authenticated owner isolation, private media object-path guard, same-owner references, cross-owner project/job rejection, and selected-column `ON DELETE SET NULL` semantics.

## Remaining work and production boundary

1. Decide and document how the newer `projects` and free-text `scene_id` should connect to Mini Cinema scene persistence; the legacy `studio_projects` / `studio_scenes` tables are not safe substitutes without a model decision.
2. Consider a separate full historical migration replay in disposable Supabase-like PostgreSQL to detect unrelated schema-chain interactions; the current workflow intentionally isolates the generation dependency segment.
3. Only after CI passes, review a production migration plan and obtain explicit approval before any Supabase SQL execution. No production migration is authorized by this document.

## Status

- Canonical candidate schema identified: **present in repository**.
- Generator column contract: **matches migration 0013 by static inspection**.
- Project relation: **API ownership check plus database composite owner-consistency constraints in migration 0025 (CI verified)**.
- Scene relation: **unresolved by design; legacy scene table is not a safe FK target**.
- Media relation: **present; composite owner-consistency constraints and delete behavior CI verified**.
- Generation migration dependency-chain test: **implemented; PostgreSQL 16 CI passes**.
- Production compatibility: **still blocked; repository CI does not apply migrations to Supabase, and migration 0013 was previously absent from the live project**.
