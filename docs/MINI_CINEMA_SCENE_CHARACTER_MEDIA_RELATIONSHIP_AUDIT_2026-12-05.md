# Mini Movie Studio scene, character and media relationship audit

Date: 2026-12-05
Scope: source-code and migration audit on the isolated generation-schema branch. Read-only with respect to hosted Supabase and Render.

## Executive result

The Mini Movie Studio currently has a useful local-first project workflow and cloud project snapshot persistence, but it does not yet persist structured scenes, reusable characters, or generated media as first-class records connected to a project. The generation schema is a foundation, not a complete cinema data model.

The full migration replay in PR #175 passed on disposable PostgreSQL 16. The generation ownership integration suite also passed on PR #174's latest documented head. These are isolated CI results, not proof that the live Supabase project has those migrations.

## Verified current behavior

### Mini Movie Studio frontend

- The four production stages are screenplay/storyboard, character descriptions, voice/sound notes, and edit/export notes.
- Stage data is stored as fields on a single project object: `story`, `storyboard`, `characters`, `voices`, and `edit`. There is no scene array or per-scene editor/data contract in the audited flow.
- Signed-in projects are mirrored to `public.projects`; the full project snapshot is serialized into `projects.settings` with `cloudSchemaVersion: 1`.
- Guests use browser local storage and an expiry/archive workflow; no guest cloud persistence.
- Project versions are local snapshots embedded in the project object. The cloud snapshot carries those settings as part of the same JSON payload.
- The project cloud loader merges local and cloud snapshots using `updatedAt`. It does not independently load scenes, characters, or media rows.

### Existing schema generations

Migration `0001_initial_schema.sql` defines a legacy family:
- `studio_projects`
- `studio_scenes` (UUID scene ID, `user_id`, FK to `studio_projects`)
- `studio_characters` (optional FK to `studio_projects`)
- `studio_media`

Migration `0005_cloud_projects_and_storage.sql` adds a separate newer `projects` table. It does not migrate legacy `studio_projects`, scenes, characters, or media into that newer project family.

Migration `0013_generation_jobs_and_assets.sql` adds:
- `generation_jobs.project_id` → `projects.id`
- `generation_jobs.scene_id` as nullable **text**, with no FK to `studio_scenes` or another scene table
- `media_assets.project_id` → `projects.id`
- `media_assets.generation_job_id` → `generation_jobs.id`

Migration `0025_owner_consistent_generation_references.sql` adds composite owner-consistent references for project/job links. It does not establish a scene relationship or migrate legacy scene/character data.

### Important consequence

There are two project families and no verified bridge between them. A UUID from `studio_scenes` is not guaranteed to belong to a row in the newer `projects` table. The current text `generation_jobs.scene_id` can contain an arbitrary value; the database cannot prove that it identifies a scene, that the scene belongs to the selected project, or that it belongs to the same owner.

The current frontend's free-text `characters` field is not a reusable character entity. The legacy `studio_characters` table is not wired into the current Mini Movie Studio workflow in the audited code.

## Risk and gap register

| Area | Current state | Risk / missing behavior |
|---|---|---|
| Project persistence | Local snapshot + cloud `projects.settings` | Whole-project JSON snapshot; no normalized scene/character/asset records |
| Scene model | One screenplay and one storyboard text field | Cannot safely generate, reorder, version, or track status per scene |
| Character model | Free-text descriptions; legacy table exists | No canonical reusable character, reference-image/voice/consent link in current flow |
| Generation ↔ scene | `scene_id text` | No FK, owner check, project-membership check, or cascade/set-null semantics |
| Asset ↔ scene | No scene field in `media_assets` | Outputs can be linked to project/job only, not a particular scene |
| Legacy/new project families | Separate tables | Blind UUID reuse or direct FK would be unsafe |
| Sync | Project-level timestamp merge | No conflict/version strategy for independently edited scene/character rows |
| Render/export | Notes only; no real render | Must not present a prepared project as a completed MP4 |

## Recommended canonical model (design only)

Do not reuse `studio_scenes` by adding a direct FK to `projects`. Keep the old family intact until an explicit data migration is designed and verified.

Introduce a canonical `project_scenes` table for the new `projects` family:
- `id uuid`, `owner_id uuid`, `project_id uuid`
- `scene_number`, `title`, `script`, `visual_prompt`, `duration_seconds`, `status`, `settings jsonb`, timestamps
- Unique keys that permit composite references, including `(id, owner_id)` and `(id, project_id, owner_id)`
- Composite FK `(project_id, owner_id) → projects(id, owner_id)`
- RLS on `owner_id = auth.uid()`

Then, in a separate migration:
1. Add nullable UUID scene references to `generation_jobs` and `media_assets`.
2. Enforce scene + project + owner consistency with composite FKs (not merely owner consistency).
3. Preserve the current `scene_id text` only during a deliberate compatibility window; do not cast arbitrary text to UUID without a preflight.
4. Add a canonical reusable `project_characters` table, with owner/project composite FK, private reference asset links, voice metadata, consent/provenance fields, and versioning.
5. Add a scene-character join table with composite keys so a character cannot be attached to another owner's scene.
6. Extend frontend persistence to load/save scene and character records separately, while retaining the existing project snapshot for backward compatibility until round-trip migration tests pass.
7. Add asset association to scenes and characters only after the asset metadata and storage-path authorization contract is tested.
8. Define conflict handling/version numbers for project, scene, character, and asset records; do not rely solely on a single project `updated_at` timestamp.

## Required tests before implementation can be considered complete

- Fresh full migration replay from the historical baseline.
- Same-owner scene/project/job/asset links succeed.
- Cross-owner project, scene, character, and asset links fail at the database level.
- A scene cannot be linked to a different project belonging to the same owner.
- RLS denies cross-account reads and writes for every new table.
- Deleting a project/scene/character has documented, tested effects; no accidental deletion of original media.
- Local ↔ cloud round-trip preserves all existing projects and versions.
- Concurrent scene edits produce an explicit conflict or versioned resolution, not silent last-write-wins.
- Generation result is attached to the exact scene and project that requested it.
- Private storage paths remain owner-scoped; no public permanent provider URLs.
- Export is only marked complete after a real media file passes codec, dimensions, duration, and A/V sync checks.

## Next implementation order

1. Add a read-only schema contract test proving the current gap: legacy scene table belongs to `studio_projects`; generation `scene_id` is text and has no FK.
2. Design and test `project_scenes` in disposable PostgreSQL, including same-owner and same-project composite constraints.
3. Design `project_characters` and scene-character join constraints.
4. Add API contracts and frontend round-trip tests.
5. Only after review and explicit approval, plan any hosted Supabase migration. Do not apply migrations to production as part of this audit.

## Safety boundary

No hosted database schema or data was changed. No production deployment, merge, paid provider call, or sample-asset deletion occurred. This document is an evidence-backed design/audit artifact, not an authorization to apply migrations.
