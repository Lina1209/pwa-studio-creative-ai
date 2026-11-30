# Character/media schema lineage — fingerprint comparison (2026-11-30)

## Executive result

A deeper comparison found an exact **column-shape match** between live `public.characters` and the base table definition in PR #7's draft migration `0012_character_library_media_links.sql`. The same draft migration also defines the legacy `media_assets` shape seen in the live database.

This is a strong schema fingerprint, but **not proof that PR #7 was applied to the live project**. PR #7 documentation explicitly labels its migrations as draft/test-only and says they must not be run against production. Do not attribute the live schema to that PR without an applied-migration record, deployment evidence, or an authoritative operator confirmation.

## Exact live fingerprint

Read-only live inspection returned these columns for `public.characters`:

- `id uuid NOT NULL DEFAULT gen_random_uuid()`
- `owner_id uuid NOT NULL`
- `name text NOT NULL`
- `description text NULL`
- `avatar_url text NULL`
- `reference_data jsonb NOT NULL DEFAULT '{}'`
- `created_at timestamptz NOT NULL DEFAULT now()`

PR #7 migration `0012_character_library_media_links.sql` defines the same seven base columns with the same types/nullability/defaults.

Live `public.media_assets` also has the same legacy base fields defined by that migration:
`id`, `owner_id`, `project_id`, `file_name`, `file_type`, `storage_path`, `metadata`, `created_at`.

However, the PR #7 migration additionally adds `media_assets.character_id`, a composite owner-bound foreign key to `characters`, and an index. The live table inspected in this audit does **not** expose `character_id`. Therefore the live schema is not an exact full match for the complete PR #7 migration as currently written.

## PR #39 is a different character-library contract

PR #39's `0022_character_library.sql` creates `studio_characters` and `studio_character_references`, and its backend service reads/writes those tables. This differs from live `characters` and from PR #7's local-first character passport model.

The repository's original `0001_initial_schema.sql` also defines a legacy `studio_characters` table, but the live public schema inventory does not contain it. Thus PR #39 is not the source of the live `characters` table, and its migration must not be applied blindly. It would introduce a second character model rather than extend the current live model.

## Decision for character library integration

- Preserve live `public.characters` as the observed current table; do not create a competing `studio_characters` table without a product/data-model decision.
- Treat PR #7 as the closest schema fingerprint and candidate design lineage, not as verified deployment provenance.
- Do not apply PR #7 migration 0012 wholesale: it contains additional media ownership constraints/columns absent from live and needs a compatibility review.
- Do not apply PR #39 migration 0022 unchanged: it creates a parallel character table and reference table and its service contract targets that different schema.
- Before selecting a canonical library model, compare PR #7's repository, cloud-import, versioning and cleanup contracts against the current live data and the user's desired character passport behavior. Preserve character identity and media references during any future migration.

## Remaining unattributed objects

The live schema inspection still has no proven source for:
- `scenes`
- `studio_prompts`
- `voice_profiles`
- `kati_realtime_voice_usage`

Their columns are now inventoried in the audit notes, but no matching main migration or PR file has yet been established. Keep them unchanged and continue read-only historical search.

## Safety

This is repository and schema inspection only. No production SQL, rows, Storage objects, RLS policies, grants, secrets, deployments, payments, or provider calls were changed.
