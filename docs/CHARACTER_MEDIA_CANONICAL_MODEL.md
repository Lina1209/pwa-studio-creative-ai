# Character and media model — canonical schema alignment

**Status:** design only; not an applied migration or implementation.
**Base:** main at `e255eaaa847f91c3baf19a187ffcb9f0aa858922`.
**Target:** the canonical PWA Studio Supabase project `kpfhliahuhdwskldilrl`.
**Safety:** no production DDL/DML, storage operations, provider calls, deployment, or mirror-project access.

## 1. Evidence and constraints

The read-only schema snapshot captured 2026-12-02 reports these canonical tables:

- `characters(id, owner_id, name, description, avatar_url, reference_data jsonb, created_at)`
- `media_assets(id, owner_id, project_id, file_name, file_type, storage_path, metadata jsonb, created_at)`
- `projects(id, owner_id, ...)`
- `scenes(id, project_id, owner_id, ..., settings jsonb)`

All four were reported with RLS enabled. The snapshot is metadata, not a restorable dump; the application migration baseline is unresolved.

The candidate generator/character PRs instead address `studio_characters` and expect media columns `kind`, `bucket_id`, and `object_path`. The initial repository migration also creates a legacy `studio_characters` with required `user_id`. These shapes are not interchangeable.

**Decision:** do not reuse or rename the legacy `studio_characters` table, and do not deploy the candidate migrations unchanged. Treat canonical `characters` and `media_assets` as the integration boundary, behind a server-side adapter that maps the verified live schema.

## 2. Target domain model

### Character profile — existing `public.characters`

Keep one account-owned character identity shared by Mini Cinema, image generation, video generation, and future avatar/social-video workflows.

Use existing columns:
- `id`, `owner_id`, `name`, `description`, `avatar_url`, `reference_data`, `created_at`.

Store structured appearance/persona metadata in `reference_data` initially, with a versioned JSON contract:
- `schema_version`
- `appearance`: stable visual traits, clothing, palette, distinguishing details
- `persona`: optional character notes, kept separate from visual identity
- `continuity`: approved consistency instructions
- `defaults`: optional preferred aspect ratio / framing, never provider secrets

Do not silently overwrite unknown keys in `reference_data`. Validate and merge only known keys. Keep prompt instructions distinct from trusted server/system instructions.

### Reference images — new join table, additive only after baseline verification

Proposed `public.character_reference_assets`:
- `id uuid primary key`
- `owner_id uuid not null references auth.users(id)`
- `character_id uuid not null references public.characters(id)`
- `media_asset_id uuid not null references public.media_assets(id)`
- `reference_role text not null default 'identity'` (identity, profile, expression, outfit, pose, environment)
- `sort_order integer not null default 0`
- `is_primary boolean not null default false`
- `created_at timestamptz not null default now()`
- unique `(owner_id, character_id, media_asset_id)`

The join row references an existing private media asset; it does not copy, move, rename, or delete the source object. Enforce same-owner integrity in server code and preferably with composite unique keys/FKs after inspecting actual PK/unique constraints. A plain FK on each id alone does not prove that the character, media asset, and join row share the same owner.

### Project and scene binding

Characters remain reusable account-level assets, not owned by one project. Add a separate `project_character_links` table only if a durable project membership/role is required; otherwise keep scene-specific character selections in `scenes.settings` with stable character UUIDs until a relational query is needed.

For durable scene production, prefer a future `scene_generation_bindings` relation with owner, project, scene, character, generation_job, and resulting media_asset IDs. Do not store provider operation IDs or secrets in client-visible JSON.

## 3. Media adapter contract

The generator must stop assuming the candidate branch's media schema. Introduce a server-side repository adapter with explicit canonical mapping:

| Domain field | Canonical `media_assets` field |
|---|---|
| asset id | `id` |
| owner | `owner_id` |
| project | `project_id` |
| filename | `file_name` |
| MIME/type | `file_type` |
| storage object key | `storage_path` |
| extra generation metadata | `metadata` |

Before implementing, verify whether current live `media_assets` has additional required columns/defaults and inspect actual Storage path conventions. The snapshot alone does not prove insert compatibility.

The adapter must:
1. Select only `owner_id = authenticated user` rows.
2. Verify the selected asset is an image using the canonical `file_type` contract.
3. Verify `storage_path` belongs to the expected private bucket/path namespace.
4. Create a short-lived signed URL or fetch bytes server-side; never expose service-role credentials.
5. Pass one explicitly selected reference image to providers that accept one image. Multiple references may be supported later only when the provider API and pricing are verified; do not imply that a list is already sent.
6. Save generated output using canonical `media_assets` fields and preserve source references.
7. Keep asset metadata and generation-job ownership consistent.

## 4. Migration strategy — not yet approved for execution

Do not run `0022_character_library.sql` as written. Do not add columns to or repurpose `studio_characters` as a shortcut.

After a disposable PostgreSQL 17 fixture is available:
1. Build a sanitized fixture representing the observed canonical `characters`, `media_assets`, `projects`, and `scenes` tables plus minimal auth/storage shims.
2. Build a separate legacy fixture containing the initial migration's `studio_characters(user_id NOT NULL, ...)`.
3. Test a new additive join-table migration against the canonical fixture.
4. Verify foreign keys, owner consistency, uniqueness, RLS, service-role-only access, and delete behavior.
5. Test backend adapters with both canonical column names and negative cross-owner cases.
6. Confirm no existing asset object or character row is modified or deleted.
7. Only then prepare a reviewed migration PR. Production application requires separate explicit approval.

The current execution environment lacks local PostgreSQL tooling; run the fixture in CI or another approved disposable environment. Do not substitute mocked REST tests for PostgreSQL contract tests.

## 5. Required test matrix

- Owner A can list and attach only Owner A's characters and image assets.
- Owner A cannot attach Owner B's asset, even if the UUID is known.
- A non-image asset cannot be attached as a visual reference.
- Duplicate attachment is idempotent and does not create duplicate rows.
- Removing a reference deletes only the join row; original media asset and storage object remain.
- Archiving a character hides it from default lists but preserves its references.
- A character with multiple references returns deterministic order and primary selection.
- Unknown `reference_data` keys survive profile edits.
- Generated image/video metadata uses canonical media columns and the correct owner.
- A failed generation or failed reference lookup does not delete source images.
- Signed URLs are short-lived and never persisted as permanent asset paths.
- Scene binding cannot cross owners or projects.
- Fresh-install and upgrade fixtures both pass.

## 6. Work sequence

1. Obtain a fresh read-only schema inventory for the canonical project, including columns, nullability, defaults, primary/unique/foreign keys, policies, and Storage path conventions.
2. Implement and test the canonical media repository adapter in an isolated branch.
3. Implement character reference join-table migration and PostgreSQL 17 contract tests.
4. Add character-profile prompt composition and explicit reference selection to image/video generation.
5. Add scene-to-character/job/media bindings for Mini Cinema.
6. Run CI, then staging checks; production only after explicit approval.

## 7. Current status

- This document is a proposal on a documentation branch.
- PR #39/#40 remain separate candidate work and are not merged.
- No migration has been applied to Supabase.
- No Render deployment, provider call, storage mutation, or secret change was performed.
- Mirror project remains untouched.
