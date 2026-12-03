# Live PostgreSQL catalog snapshot and disposable fixture plan — 2026-12-03

## Scope and safety

- Target inspected read-only: Supabase project `kpfhliahuhdwskldilrl` (PWA Studio Cr AI), link `link_6b0d362f2ba88191b042a7da7c61ed01`.
- Snapshot contains catalog metadata only. No application rows, message contents, profile values, credentials, JWTs, provider keys, or storage objects were read.
- No DDL, DML, grants, policies, migrations, Storage writes, secrets, or production settings were changed.
- This document is a reproducibility manifest, not a migration and not an instruction to replay SQL against Supabase.
- Snapshot date: 2026-12-03. Re-capture before using it as a compatibility gate.

## Catalog totals

| Object | Count |
| --- | ---: |
| `public` tables | 19 |
| `public` columns | 151 |
| constraints (all types) | 89 |
| indexes | 48 |
| RLS policies | 19 |
| triggers | 3 |
| `public` functions | 6 |
| public tables without RLS | 0 |

The six application functions counted here are in `public`; platform-owned `auth` functions are excluded. The metadata query also identified platform functions, which must not be copied into a standalone fixture without explicit need.

## Table inventory

| Table | Primary key | Main relationships / notes |
| --- | --- | --- |
| `profiles` | `id` | `id → auth.users.id`; role check admin/creator |
| `projects` | `id` | `owner_id → auth.users.id`; `project_type` default is `video`; title has no default and is nullable |
| `scenes` | `id` | `project_id → projects.id`, `owner_id → auth.users.id` |
| `media_assets` | `id` | `owner_id → auth.users.id`, nullable `project_id → projects.id`; current shape is legacy-style `file_name/file_type/storage_path/metadata` |
| `characters` | `id` | `owner_id → auth.users.id`; reference_data JSONB |
| `studio_prompts` | `id` | `owner_id → auth.users.id` |
| `voice_profiles` | `id` | `owner_id → auth.users.id` |
| `ai_usage` | `id` | identity bigint; `user_id → auth.users.id`; non-negative usage/cost checks |
| `assistant_conversations` | `id` | `user_id → auth.users.id` |
| `assistant_messages` | `id` | `conversation_id → assistant_conversations.id`, `user_id → auth.users.id` |
| `user_reports` | `id` | reporter/reported/reviewer references to auth users; status/category/length checks |
| `user_suspensions` | `id` | user/creator/revoker references to auth users; scope and reason checks |
| `admin_audit_log` | identity bigint `id` | actor/target references to auth users; server-managed append history |
| `user_notifications` | `id` | `user_id → auth.users.id`; constrained type/title/body |
| `conversation_threads` | `id` | `user_a_id/user_b_id → auth.users.id`; unique participant pair index |
| `direct_messages` | `id` | thread/sender/recipient references; attachment JSON array capped at 10 |
| `user_blocks` | `id` | blocker/blocked references; unique pair index |
| `user_profiles` | `user_id` | `user_id → auth.users.id`; username format/unique and visibility checks |
| `kati_realtime_voice_usage` | `user_id` | `user_id → auth.users.id`; non-negative hourly/daily counters; service-only grants |

All 19 tables have RLS enabled. RLS enabled does not by itself mean every table has a client policy: several server-managed tables intentionally have no authenticated policy or client grants.

## Core creative tables — exact observed columns

### projects
- `id uuid NOT NULL DEFAULT gen_random_uuid()`
- `owner_id uuid NOT NULL`
- `title text NOT NULL` (no default)
- `description text NULL`
- `project_type text NULL DEFAULT 'video'`
- `status text NULL DEFAULT 'draft'`
- `settings jsonb NOT NULL DEFAULT '{}'`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`
- PK `id`; FK `owner_id → auth.users(id)`.

### scenes
- `id uuid NOT NULL DEFAULT gen_random_uuid()`
- `project_id uuid NOT NULL`; `owner_id uuid NOT NULL`
- `title text NULL`; `scene_number integer NOT NULL DEFAULT 1`
- `script text NULL`; `visual_prompt text NULL`
- `duration_seconds integer NULL DEFAULT 10`
- `settings jsonb NOT NULL DEFAULT '{}'`
- `created_at timestamptz NOT NULL DEFAULT now()`
- PK `id`; FKs `project_id → projects(id)`, `owner_id → auth.users(id)`.

### media_assets
- `id uuid NOT NULL DEFAULT gen_random_uuid()`; `owner_id uuid NOT NULL`
- `project_id uuid NULL`; `file_name text NOT NULL`
- `file_type text NULL`; `storage_path text NULL`
- `metadata jsonb NOT NULL DEFAULT '{}'`
- `created_at timestamptz NOT NULL DEFAULT now()`
- PK `id`; FKs `owner_id → auth.users(id)`, `project_id → projects(id)`.
- No live `character_id` column and no composite owner-safe project FK were observed.

### characters / studio_prompts / voice_profiles
- `characters`: `id uuid`, `owner_id uuid`, `name text`, nullable description/avatar_url, `reference_data jsonb DEFAULT '{}'`, `created_at timestamptz DEFAULT now()`; owner FK.
- `studio_prompts`: `id uuid`, `owner_id uuid`, `title text`, `content text`, nullable category, created/updated timestamps; owner FK.
- `voice_profiles`: `id uuid`, `owner_id uuid`, `name text`, nullable language/voice_type, `settings jsonb DEFAULT '{}'`, created timestamp; owner FK.

## RLS and grants observations

- Owner-scoped `ALL` policies exist on `projects`, `scenes`, `media_assets`, `characters`, `studio_prompts`, and `voice_profiles`.
- `projects` has two overlapping permissive owner `ALL` policies: `Users manage own studio projects` and `projects_owner`. Do not remove either without a separate policy-equivalence test.
- `profiles` has separate admin, self-select, and self-update policies.
- Assistant conversation/message policies scope records to the authenticated owner and parent conversation.
- Community profile visibility is public-or-self; report insertion/read policies are reporter-scoped.
- Conversation threads and direct messages have participant-read policies. Block and notification tables have read-only user policies.
- `ai_usage`, `admin_audit_log`, `user_suspensions`, and `kati_realtime_voice_usage` are server-managed; no authenticated grants/policies were observed for the server-only set.
- Storage: `studio-media` is private, 100 MiB, with image/audio/video allowlist and four owner-folder policies (SELECT/INSERT/UPDATE/DELETE). `studio-exports` is private, 1 GiB, with no direct authenticated Storage policies observed. Preserve server-only export access.

## Triggers and functions

Observed public triggers:
- `assistant_messages`: AFTER INSERT → `touch_assistant_conversation_updated_at()`.
- `user_profiles`: BEFORE INSERT and BEFORE UPDATE → `enforce_unique_user_profile_display_name()`.

The catalog also reports a project-level realtime-voice usage function and `is_admin()`. Security-definer functions require an explicit ownership/ACL review before being represented in a test fixture. Do not copy platform-owned `auth` or `storage` internals.

## Existing PostgreSQL 17 fixture: reuse, do not duplicate

PR #86 (`test/pixel-work-postgres17-fixture`) already provides a disposable PostgreSQL 17 GitHub Actions service and a synthetic Pixel Work budget/task contract. Its fixture includes only a small creative-context subset (`projects`, `scenes`, `media_assets`) plus Pixel-specific tables. It is **not** a full reproduction of the live PWA Studio schema and is not a production migration.

Important compatibility gaps in that fixture relative to this snapshot:
- It models `projects.title` as NOT NULL, matching the live catalog, but omits some production indexes, checks, grants, and policy details.
- It models a deliberately simplified subset of RLS (SELECT-only owner policies), not the full live policy set.
- It does not include the full set of 19 public tables, 48 indexes, 89 constraints, 19 policies, and Storage configuration.
- It is suitable for the isolated Pixel Work contract it was written for; do not expand its remit silently or couple it to production credentials.

## Reproducible disposable-fixture plan

1. Keep PR #86's Pixel Work fixture isolated and unchanged for its existing contract.
2. Add a separate schema-only creative-core fixture in a new branch/PR, generated from this manifest. Start with `auth.users` stub, `profiles`, `projects`, `scenes`, `media_assets`, `characters`, `studio_prompts`, and `voice_profiles`; add the remaining relations in FK dependency order.
3. Use synthetic UUIDs only. Never export or import production rows.
4. Add explicit fixture assertions for:
   - exact columns, nullability, defaults, primary/foreign keys and indexes;
   - RLS enabled on every public table;
   - owner isolation for projects/scenes/media/characters/prompts/voices;
   - service-only access for moderation, usage, audit and Kati voice quota tables;
   - participant-only DM reads and server-managed writes;
   - Storage bucket privacy, MIME/size configuration, and absence of direct user policies on `studio-exports`.
5. Run against disposable PostgreSQL 17 in GitHub Actions only. No Supabase connection string or provider credentials in workflow.
6. Compare fixture output with a newly captured catalog manifest. Any intentional drift must be documented and reviewed; never auto-apply generated DDL to the live project.

## Blocking decisions / next gate

- Migration history is still unavailable in the target project. Do not replay or renumber the current migration chain.
- Provenance remains unknown for several live objects, notably `scenes`, `studio_prompts`, `voice_profiles`, and `kati_realtime_voice_usage`.
- The live schema is not identical to the historical migrations or PR #7 migration chain. No migration can be declared safe solely because its SQL parses on PostgreSQL 17.
- Next implementation step: build the isolated creative-core fixture as a separate test-only branch and verify it against the manifest; then prepare a statement-to-catalog reconciliation matrix. Production rollout remains a separately approved activity.
