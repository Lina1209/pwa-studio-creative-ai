# Live private studio tables — RLS and index evidence (2026-11-30)

## Live policy findings

Read-only inspection of `pg_policies` confirms:

- `characters`: authenticated ALL policy with both USING and WITH CHECK restricted to `owner_id = auth.uid()`.
- `media_assets`: same owner-only authenticated ALL policy.
- `scenes`: same owner-only authenticated ALL policy.
- `studio_prompts`: same owner-only authenticated ALL policy.
- `voice_profiles`: same owner-only authenticated ALL policy.
- `kati_realtime_voice_usage`: no client policy was returned; RLS is enabled. Treat as backend/service-role-only and verify server access/grants before relying on it.

No cross-owner predicate or public/anon policy was observed for these tables. This is a positive baseline, not a complete security certification: grants, views, functions, service-role endpoints, and Storage object access must still be checked as one system.

## Live indexes observed

- `characters`: primary key on id; `idx_characters_owner(owner_id)`.
- `media_assets`: primary key on id; `idx_media_owner(owner_id)`.
- `scenes`: primary key on id; `idx_scenes_owner(owner_id)`; `idx_scenes_project(project_id)`.
- `studio_prompts`: primary key on id; `idx_prompts_owner(owner_id)`.
- `voice_profiles`: primary key on id; `idx_voices_owner(owner_id)`.
- `kati_realtime_voice_usage`: primary key on user_id.

These simple owner indexes are sufficient for basic owner filtering, but future pagination/order-by workloads may need composite indexes after query plans and actual workload are measured. Do not add speculative indexes to production.

## Data-model implications

The live `scenes` table includes `project_id`, `owner_id`, title, scene_number, script, visual_prompt, duration_seconds, settings and created_at. It differs in naming and shape from the original `studio_scenes` table in migration 0001. The live table's owner policy protects row ownership, but the schema should also enforce that the referenced project belongs to the same owner (via a composite foreign key or trusted server-side ownership validation). Inspect live foreign keys before deciding whether this invariant already exists.

The live `voice_profiles` and `studio_prompts` tables are owner-scoped and indexed, but their migration provenance remains unknown. `kati_realtime_voice_usage` has a user_id primary key and hourly/daily counters; it is a usage limiter/counter, not a customer credit wallet or provider-cost ledger.

## Provenance status

- `characters` and legacy `media_assets`: column-shape fingerprint matches the base definitions in PR #7 migration 0012, but this does not prove that draft migration was applied. The live media_assets table lacks the additional `character_id` column defined by that full draft migration.
- `scenes`, `studio_prompts`, `voice_profiles`, `kati_realtime_voice_usage`: still unattributed to a specific applied migration or historical PR.
- PR #39's `studio_characters` contract is separate and should not be merged/applied unchanged over the live `characters` contract.

## Next verification

1. Inspect foreign keys for `scenes.project_id` and any owner-composite relationship.
2. Inspect grants and all functions/views that read or write these tables.
3. Locate the original source SQL for `scenes`, `studio_prompts`, `voice_profiles`, and `kati_realtime_voice_usage`; if it cannot be proven, record them as baseline-adopted objects rather than inventing history.
4. Run cross-account tests in a disposable Supabase project before any change.

No production rows, policies, grants, indexes, secrets, Storage objects, payments, provider calls, or deployments were changed.
