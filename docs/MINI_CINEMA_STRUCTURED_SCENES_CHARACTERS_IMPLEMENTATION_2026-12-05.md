# Mini Cinema structured scenes and project characters — implementation candidate

Date: 2026-12-05

## Scope

This draft adds a normalized, owner-scoped data model for Mini Cinema scenes, project characters, and scene-character links. It is additive and does not change frontend behavior, provider calls, production databases, or existing project snapshots.

## Tables

- `project_scenes`: ordered screenplay/storyboard scenes belonging to one `projects` row and one owner.
- `project_characters`: project-scoped character profiles, voice settings, consent metadata, provenance, and an optional reference asset.
- `scene_character_links`: explicit many-to-many scene/character participation, constrained to the same owner and project.

## Generation and media references

- Adds nullable `project_scene_id` to `generation_jobs` and `media_assets`.
- Composite foreign keys include `owner_id` and `project_id`, so a scene reference cannot cross owners or projects.
- Deleting a scene clears only `project_scene_id`; it preserves the job/asset, project and owner.
- Deleting a scene cascades its scene-character links.
- Existing free-text `generation_jobs.scene_id` is preserved without casting, backfilling, or rewriting. Existing local project snapshots and legacy `studio_* ` tables remain untouched.

## Security

- RLS enabled on all three new tables.
- Authenticated users receive CRUD grants, constrained by owner policies.
- Project and character links use composite foreign keys; character reference assets must belong to the same owner and project.
- No prompts, provider payloads, API keys, signed URLs, or raw storage paths are added to the new character metadata model.

## Compatibility and limitations

- This first version scopes characters to a project. Reusable global character identities across projects need a separately designed canonical character library and explicit sharing/consent model.
- This migration does not bridge legacy `studio_projects`, `studio_scenes`, `studio_characters`, or `studio_media` to the newer `projects`/generation model.
- No frontend loader/saver, API endpoints, migration application, or production rollout is included.
- PostgreSQL 15+ is required for selected-column `ON DELETE SET NULL` syntax used by the existing migration 0025 and this migration.

## Validation

The full historical migration replay workflow is extended through migration 0026. Its disposable PostgreSQL integration test checks:
- same-owner/same-project scene, character, and link creation;
- rejection of cross-owner and cross-project references;
- RLS visibility boundaries;
- generation-job and media-asset scene references;
- scene deletion behavior and cascading scene-character links.

A passing GitHub Actions run validates only the disposable PostgreSQL fixture, not the hosted Supabase project. Production remains unchanged and migration 0026 must not be applied without separate review and explicit authorization.

## CI evidence

- Full historical migration replay workflow run: `47540078524`.
- Head commit: `332747b590e9d13b158456ceeef2b4d95015bc77`.
- Disposable PostgreSQL 16 replay applied migrations `0001–0020`, `0023–0026` successfully.
- Integration assertions passed for same-owner/same-project links, cross-owner/cross-project rejection, RLS, structured generation/media scene references, and scene deletion semantics.
- This remains isolated CI evidence only; it does not validate the hosted Supabase project or authorize applying the migration there.
