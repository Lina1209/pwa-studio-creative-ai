# Pixel Work: verified live-schema and advisor snapshot

**Checked:** 2026-12-02 (UTC)  
**Target:** intended Supabase project `kpfhliahuhdwskldilrl` (PostgreSQL 17.12, eu-central-1).  
**Scope:** read-only metadata and Supabase advisor results only. No row contents, auth users, emails, storage object names, keys, or secrets exported.

## 1. Migration history: important clarification

The Supabase project metadata reports PostgreSQL **17.12.0.000**.

The Supabase migration-list API returned an empty application migration list. A read-only catalog query confirmed:
- `supabase_migrations` schema: absent;
- `supabase_migrations.schema_migrations`: absent;
- `storage.migrations`: present.

The Storage service's own migration relation exists and contains Storage subsystem history; it is **not** evidence of the application's migration history. Do not confuse the two.

This confirms that the deployed application's migration baseline cannot currently be reconstructed from the Supabase migration ledger. It does not prove that no application migrations were ever applied.

## 2. Current public application schema

The verbose table inventory returned 18 public tables. All 18 have RLS enabled; none has FORCE ROW LEVEL SECURITY enabled.

| Table | Primary key | Key ownership/reference shape |
|---|---|---|
| `profiles` | `id uuid` | `id -> auth.users.id` |
| `projects` | `id uuid` | `owner_id -> auth.users.id` |
| `characters` | `id uuid` | `owner_id -> auth.users.id` |
| `scenes` | `id uuid` | `owner_id -> auth.users.id`, `project_id -> projects.id` |
| `media_assets` | `id uuid` | `owner_id -> auth.users.id`, nullable `project_id -> projects.id` |
| `studio_prompts` | `id uuid` | `owner_id -> auth.users.id` |
| `voice_profiles` | `id uuid` | `owner_id -> auth.users.id` |
| `ai_usage` | `id bigint` | `user_id -> auth.users.id`, unique request id |
| `assistant_conversations` | `id uuid` | `user_id -> auth.users.id` |
| `assistant_messages` | `id uuid` | conversation + user references |
| `user_reports` | `id uuid` | reporter, reported user, reviewer references |
| `user_suspensions` | `id uuid` | user, creator, revoker references |
| `admin_audit_log` | `id bigint` | actor and optional target user references |
| `user_notifications` | `id uuid` | `user_id -> auth.users.id` |
| `conversation_threads` | `id uuid` | two user references; unique ordered pair |
| `direct_messages` | `id uuid` | thread, sender, recipient references |
| `user_blocks` | `id uuid` | blocker and blocked user references |
| `user_profiles` | `user_id uuid` | `user_id -> auth.users.id` |
| `kati_realtime_voice_usage` | `user_id uuid` | `user_id -> auth.users.id` |

The current inventory contains `projects`, `scenes`, and `media_assets`; it does not contain legacy `studio_projects`, `studio_scenes`, or `studio_media`. This independently confirms the migration-chain mismatch recorded in the parent audit.

The current public schema still has no Pixel Work tables such as `pixel_work_tasks`, `pixel_work_outbox`, `pixel_work_budget_accounts`, `pixel_work_budget_ledger`, `pixel_work_budget_reservations`, or `pixel_work_provider_cost_events`.

## 3. RLS and policy snapshot

RLS is enabled on all 18 public tables. The policy catalog currently returns owner/participant policies for projects, scenes, media, characters, prompts, voices, assistant history, direct messages, threads, blocks, notifications, user profiles, reports, and profile administration.

Four tables have RLS enabled but **no policies**:
- `admin_audit_log`
- `ai_usage`
- `kati_realtime_voice_usage`
- `user_suspensions`

This is fail-closed for ordinary client roles: RLS without policies denies row access. It is not evidence that the data is public. Server-side access through privileged roles remains a separate trust boundary and must be controlled by backend authorization.

The snapshot also shows duplicate permissive policies:
- `profiles`: admin policy overlaps the own-profile select/update policies;
- `projects`: two ALL policies use the same owner predicate.

These should be reviewed for intended OR semantics and simplified only after checking backend and UI expectations. The current duplicate `projects` policies have the same ownership condition; the advisor finding is a performance/maintenance concern, not proof of an ownership bypass.

## 4. Security advisor findings

The live Supabase Security Advisor returned:

### 4.1 SECURITY DEFINER function exposure warnings

It flags the following routines as executable by broad roles:
- `public.handle_new_user()` — flagged for anon and authenticated;
- `public.rls_auto_enable()` — flagged for anon and authenticated;
- `public.is_admin()` — flagged for authenticated.

All three are SECURITY DEFINER. The catalog snapshot shows fixed search paths. The trigger/event-trigger nature of some routines matters: an advisor warning is a reason to inspect effective EXECUTE grants and callable behavior, not by itself proof that an attacker can invoke a useful privileged operation through PostgREST.

**Priority:** verify routine ACLs and actual RPC exposure. Revoke unnecessary EXECUTE grants from `PUBLIC`, `anon`, and `authenticated` while preserving only required trigger execution and the intended authenticated admin-check behavior. Do not blindly revoke or change functions until the trigger dependencies and backend call paths are verified.

### 4.2 Leaked password protection

Auth advisor reports leaked-password protection is disabled. This is an Auth configuration setting, not a SQL schema defect. Review and enable in Auth settings after confirming the desired signup/login behavior.

### 4.3 RLS tables without policies

The four tables above have no policies. This blocks ordinary client-role access, but verify that this is intentional and that the backend uses the correct server-only path. Do not add broad authenticated policies simply to clear the advisor.

## 5. Performance advisor findings

The live Performance Advisor returned:
- **18** RLS init-plan warnings: policies repeatedly evaluate `auth.uid()` or related auth context per row. Where semantically equivalent, use scalar subqueries such as `(select auth.uid())` to allow PostgreSQL to evaluate the value once per statement.
- **8** unindexed foreign keys: audit-log target, assistant-message user, direct-message sender, media project, report target/reviewer, and suspension creator/revoker references.
- **6** multiple-permissive-policy warnings: profiles SELECT/UPDATE and projects ALL operations.
- **12** indexes reported unused at the time of inspection.

Unused-index findings are not instructions to delete indexes. This project is young and lightly used; retain indexes needed for expected workload and FK/ownership paths until query patterns and index usage are reviewed.

## 6. Storage metadata

Two private buckets were returned:
- `studio-media`: 100 MiB limit, image/audio/video MIME allowlist;
- `studio-exports`: 1 GiB limit, video/audio/subtitle MIME allowlist.

No storage object names or contents were read.

## 7. Fixture decision

This is now a materially better basis for a disposable PostgreSQL 17 test fixture, but it is **not yet a complete Supabase clone**. The next fixture should include:
1. exact definitions of the 18 public application tables, their indexes and constraints;
2. exact RLS policies and relevant role grants;
3. relevant public function definitions, owners, ACLs, and triggers;
4. synthetic `auth.users`, `auth.uid()`, and role stubs for tests;
5. only the Storage compatibility surface required by a particular test (not a copy of the full Storage service);
6. synthetic users/projects only.

Do not export or replay production user rows. Do not connect the fixture to production or mirror. Do not apply Pixel migrations until the fixture exists and migration design is reviewed.

## 8. Actions deliberately not taken

- No SQL DDL or DML was run.
- No RLS policy, function, grant, Auth setting, bucket, or extension was changed.
- No migration was applied.
- No project branch was created (Supabase development branches can incur hourly charges).
- No production data was exported.
- No provider calls, Pixel funding, Kati budget changes, deployment, or merge occurred.

**Next engineering step:** prepare a sanitized PostgreSQL 17 fixture from this metadata and the checked-in repository evidence, then run Pixel-specific DB contract tests against that disposable fixture. Security advisor findings should be tracked separately as a read-only remediation backlog.
