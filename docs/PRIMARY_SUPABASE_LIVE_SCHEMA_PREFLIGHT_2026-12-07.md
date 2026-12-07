# Primary Supabase live-schema preflight — 2026-12-07

Status: read-only inspection completed from the Supabase SQL Editor for the primary project `PWA Studio Cr AI`. This document records observed results only. No migration, DDL, data update, Storage write, or deployment was performed.

## Observed live schema

### `public.media_assets`

Observed columns:

| Column | Type | Nullable |
|---|---|---|
| id | uuid | no |
| owner_id | uuid | no |
| project_id | uuid | yes |
| file_name | text | no |
| file_type | text | yes |
| storage_path | text | yes |
| metadata | jsonb | no |
| created_at | timestamptz | no |

Observed indexes:
- `media_assets_pkey` on `id`
- `idx_media_owner` on `owner_id`

The live dependency query returned no foreign keys referencing `public.media_assets`. The table count was 0; therefore the observed counts of missing `storage_path`, `file_type`, and `metadata.size_bytes` were also 0. The reported aggregate metadata byte total was 0.

Important: the absence of FK rows is a fact about the inspected live schema, not proof that no application-level references exist. JSONB snapshots and text-serialized fields are outside FK discovery.

### Character library

The live `public.characters` columns were:

- `id uuid NOT NULL`
- `owner_id uuid NOT NULL`
- `name text NOT NULL`
- `description text NULL`
- `avatar_url text NULL`
- `reference_data jsonb NOT NULL`
- `created_at timestamptz NOT NULL`

The live table contained 0 rows; no character had an avatar or non-empty `reference_data`.

The table-name inspection for media/character/image/collection-related names returned only `characters` and `media_assets`. In particular, no live `character_media_references`, `studio_character_references`, favorites, collections, or image-version table was returned by that inspection.

### Critical application/schema mismatch

The current canonical `backend/app/services/character_service.py` reads and writes fields `appearance_notes`, `is_archived`, and `updated_at`, and reads/writes `public.character_media_references`.

Those columns and that relation were **not present** in the inspected live schema. The canonical character API therefore requires the additive canonical-character migration (migration 0023 in this repository) before it can be expected to work against this database. Do not claim this migration has run.

Migration 0023 also adds canonical media aliases when absent and creates `character_media_references`. Migration 0024 later enforces non-null canonical media fields. The current live `media_assets` table already has the canonical names, but `file_type` and `storage_path` are nullable. With the observed zero media rows, there were no existing rows to backfill at inspection time; this does not replace testing the migration chain against a representative schema.

### Storage

The live bucket query returned:

| Bucket | Public | Per-object size limit |
|---|---:|---:|
| studio-media | false | 104857600 bytes (100 MiB) |
| studio-exports | false | 1073741824 bytes (1 GiB) |

The read-only grouped query against `storage.objects` returned no rows. This indicates no objects were returned by that query at inspection time; verify again in staging before any cleanup workflow. Both buckets are private.

The application upload cap inspected in code is 50 MiB, below the `studio-media` bucket's 100 MiB per-object limit. Keep the application cap authoritative unless the product deliberately changes it.

## Mini Cinema project preservation findings

The live `projects` table has the columns expected by the current cloud persistence code: `id`, `owner_id`, `title`, `description`, `project_type`, `status`, `settings`, `created_at`, and `updated_at`.

The live `scenes` table exists with project/owner identifiers, script, visual prompt, duration, settings, and created timestamp. The inspected count was 7 projects and 0 scene rows.

All 7 projects had non-empty `settings`. The settings key/type inspection showed:
- `characters`: string in all 7 projects
- `storyboard`: string in all 7 projects
- `versions`: array in all 7 projects
- `cloudSchemaVersion`: number in all 7 projects
- `completedSteps`: array in all 7 projects
- Other workflow keys included `story`, `idea`, `genre`, `voices`, `edit`, `frame`, `duration`, and timestamps.

The per-project `versions` array lengths observed were 20, 11, 6, 13, 0, 10, and 6. Six projects had non-empty `characters` strings and six had non-empty `storyboard` strings; one project had both fields empty.

A targeted boolean check found no HTTP(S) URL or UUID pattern in the two top-level serialized strings `settings.characters` and `settings.storyboard`. This check did **not** inspect every nested value in all `settings` keys or every version snapshot, and does not prove there are no references elsewhere.

The current Mini Cinema cloud code serializes the project snapshot into `projects.settings`; it does not require rows in `scenes` for the screenplay/storyboard text currently stored in settings. The seven existing project records and their version arrays must be preserved unchanged during any media/character migration.

## Safety conclusions

1. Do not physically delete `media_assets` rows as the ordinary delete path. The live schema currently has no discovered FK protections, while application snapshots can hold references that FK queries cannot see.
2. Do not treat an empty `media_assets` table as proof that the seven projects contain no character or media history.
3. Do not rewrite `projects.settings.characters` or `storyboard` based only on their SQL type or first character. The app currently treats them as text fields.
4. Do not run migrations 0023/0024 in production as part of this audit. First test the ordered migration chain on a disposable database shaped like the inspected live schema, including the legacy `characters` columns and all seven project settings structures.
5. Before enabling the canonical character API, verify migration 0023 supplies the exact missing fields and `character_media_references`; then run backend tests and an isolated two-user API/Storage test.
6. Build media quota accounting as a durable, owner-serialized reservation/finalization/release workflow. Do not infer quota from bucket per-object limits or from `metadata.size_bytes` alone.
7. Implement soft-delete/tombstone plus retryable cleanup only after reference-retention policy is tested against project settings and version snapshots.

## Next verification work

- Inspect every nested `projects.settings` and `versions[*].data` shape using boolean/count-only diagnostics; do not expose project text or edit stored rows.
- Test migrations 0023 and 0024 on a disposable schema cloned from the observed column layout, with representative empty and non-empty fixtures.
- Add/confirm automated schema-contract tests that fail clearly when the canonical character columns/relation are missing.
- Keep the PR draft/unmerged. No production deployment or live database mutation is authorized by this diagnostic.


## Follow-up: project snapshot/version reference scan

A second read-only query scanned each complete `projects.settings` JSON representation and the serialized `versions` array for HTTP(S) URLs and common media-reference property names (`asset_id`, `media_asset_id`, `character_id`, `avatar_url`, `image_url`, `storage_path`).

For all 7 projects:
- `has_url = false`
- `has_media_reference_keys = false`
- `versions_have_url = false`

Version counts remained 20, 11, 6, 13, 0, 10, and 6.

This is reassuring evidence that the current project settings/version snapshots do not contain obvious URL or named media-reference fields. It is not proof that no opaque/encoded reference exists, nor does it validate every future snapshot shape. The existing project rows and versions remain preservation-critical.

## Migration preflight interpretation (not execution)

Against the observed live schema, migration 0023 appears structurally additive for the missing character contract:
- Adds `appearance_notes`, `is_archived`, and `updated_at` to the existing `characters` table if absent.
- Creates `character_media_references`.
- Adds the canonical media columns only if absent; they already exist in the live schema.
- Creates supporting indexes and enables RLS on the new/character tables.

Migration 0024 checks for missing canonical `file_name`, `file_type`, or `storage_path` values before setting those columns NOT NULL. At the time of inspection `media_assets` had zero rows, so the guard would find zero invalid rows if the table remains unchanged. This is a preflight inference only; neither migration has been executed.

Before production use, the ordered migration chain still needs to be applied and tested on a disposable database initialized from the repository's full migration history and then reconciled to the observed live schema. Verify policies, grants, triggers, FK behavior, and API service-role access as well as columns. Do not use production as the test environment.
