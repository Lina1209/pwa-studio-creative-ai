# Supabase Grants, Storage and Routine Security Snapshot — 2026-12-03

**Scope:** read-only catalog and Supabase Advisor inspection of canonical project `kpfhliahuhdwskldilrl` only. No mirror project was accessed. No SQL or configuration changes were applied.

## Executive summary

The current access model has several positive boundaries:

- Client roles have only `USAGE` on the `public` schema; they do not have schema `CREATE`.
- Sensitive accounting/moderation tables are RLS-enabled with no client policies and no authenticated table grants.
- Both Storage buckets are private. User object policies are limited to the `studio-media` bucket and the first folder segment matching `auth.uid()`.
- The Kati realtime quota function is executable only by `service_role` (and the database owner).
- `is_admin()` is executable by `authenticated`, not `anon`, and checks the caller's own `auth.uid()` against `profiles.role='admin'`.

The main items requiring controlled follow-up are:
1. Supabase Advisor flags two SECURITY DEFINER trigger/event-trigger functions as callable through RPC. Catalog inspection confirms their return types are `trigger` and `event_trigger`, so they are not ordinary RPC functions; this is likely an advisor false positive for the direct RPC path. Still review whether PUBLIC EXECUTE can be narrowed safely without disrupting their registered trigger/event-trigger use.
2. Leaked-password protection is disabled in Auth. This is a dashboard-level security setting and needs explicit owner approval before changing.
3. Six performance warnings identify duplicate permissive policies (especially the two equivalent `projects` policies) and 18 RLS init-plan opportunities. No policy was changed.
4. Storage system tables have broad SQL table grants to client roles, but RLS is enabled on `storage.objects` and `storage.buckets`; actual object authorization is governed by Storage RLS policies. Do not infer that a private bucket is public merely from these underlying grants.

## 1. Schema-level privileges

Read-only `pg_namespace.nspacl` inspection:

- `public`: `anon` and `authenticated` have USAGE only; neither has CREATE.
- `storage`: `anon` and `authenticated` have USAGE only; neither has CREATE.
- The database owner and Supabase-managed roles retain their platform-specific privileges.

This is important for SECURITY DEFINER review: application client roles cannot create objects in `public` to shadow names used by routines with a fixed `search_path=public`.

## 2. Public table grants and RLS boundaries

### Authenticated client role

Observed table grants are limited to the application-facing tables:

- SELECT: assistant conversations/messages, characters, conversation threads, direct messages, media assets, profiles, projects, scenes, studio prompts, user blocks, notifications, user profiles, reports, voice profiles.
- INSERT: assistant conversations/messages, characters, media assets, projects, scenes, studio prompts, user reports, voice profiles.
- UPDATE: assistant conversations/messages, characters, media assets, projects, scenes, studio prompts, voice profiles.
- DELETE: assistant conversations/messages, characters, media assets, projects, scenes, studio prompts, voice profiles.

No authenticated table grants were returned for `admin_audit_log`, `ai_usage`, `kati_realtime_voice_usage`, or `user_suspensions`.

### Service role

The service role has server-side grants for operational tables, including AI usage insertion, audit-log insertion/reading, moderation workflows, notifications, community projections, and messaging. Some system/operational tables are intentionally not directly exposed to authenticated clients.

The full grant list is intentionally summarized here rather than copied wholesale; the exact read-only query output is part of the audit evidence. Do not widen client grants just to make internal accounting data visible in the Data API.

### RLS-enabled tables without client policies

The Advisor reports four tables with RLS enabled and no policies:

- `public.admin_audit_log`
- `public.ai_usage`
- `public.kati_realtime_voice_usage`
- `public.user_suspensions`

This is consistent with their server-managed design. Keep them closed to ordinary authenticated/anonymous clients. Service-role behavior is separate from client RLS policies.

## 3. Storage boundary

Live bucket configuration:

| Bucket | Public | Max size | Client object policies |
|---|---:|---:|---|
| `studio-media` | false | 100 MiB | Authenticated SELECT/INSERT/UPDATE/DELETE scoped to bucket and owner folder |
| `studio-exports` | false | 1 GiB | No direct authenticated object policies |

The four authenticated policies on `storage.objects` are scoped to:

- `bucket_id = 'studio-media'`
- first folder component of object key equals the caller's `auth.uid()`

The INSERT policy uses the same bucket/folder condition in WITH CHECK. UPDATE has both USING and WITH CHECK with the same ownership restriction. SELECT and DELETE use the same bucket/folder ownership filter.

Catalog confirms RLS is enabled on both `storage.objects` and `storage.buckets`. The client roles have underlying SQL grants on Storage system tables, but RLS remains the row/object authorization boundary. No direct user policy for `studio-exports` was observed. Preserve the current server-only export boundary and API-proxy design.

## 4. SECURITY DEFINER routine review

| Routine | Return type | EXECUTE ACL | Fixed search_path | Assessment |
|---|---|---|---|---|
| `consume_kati_realtime_session(uuid,integer,integer)` | boolean | postgres, service_role | public | Intended service-only quota operation; no authenticated/anon execute grant. |
| `enforce_unique_user_profile_display_name()` | trigger | postgres, service_role | public | Trigger-only routine; no client execute grant. |
| `handle_new_user()` | trigger | default PUBLIC ACL | public | Trigger return type; cannot be invoked as a normal PostgREST RPC function. Advisor flags it, but direct RPC invocation is not a valid call path. Review narrowing PUBLIC ACL as a hardening change only after confirming trigger execution semantics. |
| `is_admin()` | boolean | postgres, authenticated, service_role | public | Authenticated RPC is possible, but the function only checks `profiles.id = auth.uid()` and `role='admin'`; no anon execute grant. It is used by profile RLS. Keep its identity binding intact. |
| `rls_auto_enable()` | event_trigger | default PUBLIC ACL | pg_catalog | Event-trigger-only routine; cannot be invoked as a normal PostgREST RPC function. Advisor's direct RPC warning is likely a false positive for this return type. Registered as `ensure_rls` on `ddl_command_end`. |

Additional observations:

- `handle_new_user()` is registered as an Auth user creation trigger (from the previously inspected trigger inventory) and uses `NEW` values to create the matching profile.
- `rls_auto_enable()` is registered as a PostgreSQL event trigger named `ensure_rls`, enabled for `ddl_command_end`. Its body limits automatic RLS enablement to newly created tables in `public` and uses `pg_catalog` as its search path.
- `is_admin()` uses a fixed search path and an explicit caller identity predicate. It is SECURITY DEFINER because profile RLS needs to query the profile role without recursive RLS.
- No function was modified, and no EXECUTE grant was revoked.

## 5. Supabase Security Advisor findings

Fresh security Advisor inspection on 2026-12-03 returned:

- 4 INFO findings: RLS enabled with no policies on the four server-managed tables listed above.
- 2 WARN findings for `anon` execution of `handle_new_user()` and `rls_auto_enable()`.
- 3 WARN findings for authenticated execution of `handle_new_user()`, `is_admin()`, and `rls_auto_enable()`.
- 1 WARN finding: leaked-password protection disabled.

The routine findings need interpretation by PostgreSQL routine return type and registered trigger binding. Do not blindly revoke EXECUTE from trigger/event-trigger routines based only on the advisor warning. A follow-up disposable test should prove that trigger and event-trigger behavior remains correct after any proposed ACL change.

**Auth hardening recommendation:** enable leaked-password protection after an owner-approved change window and confirm the effect on signup/password-change UX. No setting was changed.

## 6. Performance Advisor findings (not applied)

The performance Advisor reports:

- 18 RLS init-plan warnings where `auth.uid()` or another auth function could be wrapped as `(select auth.uid())` to avoid per-row re-evaluation.
- 6 multiple-permissive-policy warnings: two for `profiles` and four for `projects`.
- 8 foreign keys without covering indexes.
- 12 unused-index notices.

The two `projects` policies have equivalent owner predicates and are a cleanup candidate. The `profiles` policies are not interchangeable because the admin and self-access paths differ. Do not drop or rewrite policies based solely on advisor output. Capture EXPLAIN plans and add role-based regression tests first. Unused-index notices are workload snapshots, not proof that an index is safe to drop.

## 7. Required follow-up before a production migration

1. Add disposable PostgreSQL tests for all four server-managed tables: anon/authenticated denied; service-role operations allowed only where required.
2. Add trigger/event-trigger tests that distinguish valid trigger invocation from invalid RPC invocation.
3. Test `is_admin()` for anonymous, creator, and admin identities, including profile RLS recursion behavior.
4. Add Storage policy tests for owner folder, another user's folder, wrong bucket, and `studio-exports`.
5. Reconcile the current Storage table grants with the Supabase-managed baseline before proposing any revocation; do not alter managed Storage grants ad hoc.
6. Evaluate leaked-password protection separately as an Auth dashboard setting requiring approval.
7. Only after tests, propose a small reviewed ACL/policy migration. No broad grants or blanket revokes.

## Explicit non-actions

This snapshot used SELECT/catalog queries and read-only Advisor calls only. It did not change grants, schema ACLs, RLS, policies, functions, triggers, Storage buckets, Auth settings, migration history, secrets, Render, or production data. The mirror Supabase project was not accessed.
