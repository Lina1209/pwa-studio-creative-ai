# Pixel Work: live Supabase schema metadata snapshot

**Captured:** 2026-12-02  
**Target project:** `kpfhliahuhdwskldilrl` — PWA Studio Cr AI.  
**Read account that succeeded:** `haritonova-lyudm@yandex.ru`. The linked identities Primary and Lina1209 returned permission errors for this same project during this session.  
**Scope:** read-only metadata only. No application row contents were exported or inspected.

> This is a metadata snapshot, not a restorable dump and not a complete production migration baseline.

## Application tables

The read-only table inventory returned 18 public application tables; all report RLS enabled:

- `admin_audit_log`
- `ai_usage`
- `assistant_conversations`
- `assistant_messages`
- `characters`
- `conversation_threads`
- `direct_messages`
- `kati_realtime_voice_usage`
- `media_assets`
- `profiles`
- `projects`
- `scenes`
- `studio_prompts`
- `user_blocks`
- `user_notifications`
- `user_profiles`
- `user_reports`
- `user_suspensions`
- `voice_profiles`

Correction: the inventory contains **19** public application tables (the list above is authoritative); the earlier advisor summary's count of 18 referred to a prior inventory and must not be reused as the current total.

## Core schema facts observed

- `projects`: UUID id, UUID owner_id, title, description, project_type, status, JSONB settings, timestamps.
- `scenes`: UUID id, UUID project_id, UUID owner_id, title, scene_number, script, visual_prompt, duration_seconds, JSONB settings, created_at.
- `media_assets`: UUID id, UUID owner_id, optional project_id, file_name, file_type, storage_path, JSONB metadata, created_at.
- `characters`: UUID id, UUID owner_id, name, description, avatar_url, JSONB reference_data, created_at.
- `voice_profiles`: UUID id, UUID owner_id, name, language, voice_type, JSONB settings, created_at.
- `ai_usage` is usage telemetry (provider/model/token/cost fields), not a customer wallet, ledger, durable queue, or provider reservation system.
- `kati_realtime_voice_usage` stores hourly/daily session counters; it is not Pixel's budget.
- Storage buckets observed: `studio-media` and `studio-exports`; both are private.

## RLS policy observations

All 19 public tables have RLS enabled. The read-only policy inventory showed:
- Owner-scoped policies on projects, scenes, media_assets, characters, studio_prompts, and voice_profiles.
- User-owned conversation/message policies, participant-scoped direct-message reads, and user-scoped notification/profile/report/block policies.
- `admin_audit_log`, `ai_usage`, `kati_realtime_voice_usage`, and `user_suspensions` have RLS enabled but no policies. This may be intentional server-only access; validate grants and service paths before any change.
- Duplicate permissive policies exist on `profiles` and `projects`; do not remove without checking effective access semantics.

## Function and security observations

Read-only metadata showed SECURITY DEFINER functions:
- `handle_new_user()`: trigger function; execute privilege appears available to anon and authenticated according to `has_function_privilege`.
- `is_admin()`: stable helper; authenticated execute appears available.
- `rls_auto_enable()`: event-trigger function; execute privilege appears available to anon and authenticated.
- Other public functions include Kati voice session accounting and profile display-name enforcement.

Function bodies were inspected for the three functions above. They use fixed search paths; no grants were changed. Advisor findings must be reviewed in context: trigger/event-trigger functions are not ordinary RPC functions, so do not apply blanket revocations without testing their intended invocation paths.

## Advisor findings captured 2026-12-02

### Security
- 4 RLS-enabled tables without policies: `admin_audit_log`, `ai_usage`, `kati_realtime_voice_usage`, `user_suspensions`.
- 2 SECURITY DEFINER functions flagged executable by anon.
- 3 SECURITY DEFINER functions flagged executable by authenticated.
- Leaked-password protection disabled in Supabase Auth.

### Performance
- 8 foreign keys without covering indexes.
- 18 RLS init-plan warnings.
- 12 indexes reported unused (do not drop based on this alone).
- 6 multiple-permissive-policy warnings, concentrated on `profiles` and `projects`.

These are findings for a separate remediation review, not permission to modify production automatically.

## Migration-history evidence and limitations

- Supabase connector `list_migrations` returned an empty list.
- `information_schema` shows `auth.schema_migrations`, `realtime.schema_migrations`, and `storage.migrations`; these are not proof of the application migration ledger.
- Earlier read-only checks found no `supabase_migrations.schema_migrations` relation.
- Repository audit found 12 checked-in application SQL files on main, including duplicate `0005` prefixes, legacy `studio_*` objects, and dependencies on Supabase auth/storage objects.
- Therefore the production application migration baseline remains unresolved. Do not infer that no migrations were ever applied.

## PostgreSQL 17 test boundary

- The current execution container has no `docker`, `podman`, or `psql` binary.
- A disposable PostgreSQL 17 test must therefore run in an ephemeral CI service container or another separately approved environment.
- Supabase-managed auth/storage objects must be represented only by minimal, clearly marked test shims required by the Pixel-only test scope.
- Do not replay PR #2 migrations unchanged and do not create duplicate `studio_*` tables to satisfy legacy references.
- Keep Pixel task/accounting isolated from customer generation credits and Kati request/voice paths.
- No Supabase development branch was created (it may incur compute charges).

## Explicit non-actions

No production DDL/DML, migration application, schema/policy/grant/index change, user data export, secret handling, provider spend, deployment, or merge. Mirror project untouched.
