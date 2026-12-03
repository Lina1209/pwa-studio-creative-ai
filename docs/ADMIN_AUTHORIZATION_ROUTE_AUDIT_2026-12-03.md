# Administrative authorization and privilege audit

Date: 2026-12-03  
Scope: source review of the canonical backend plus read-only catalog/ACL inspection of the confirmed Supabase project `kpfhliahuhdwskldilrl`. No production writes were performed.

## Executive result

The currently implemented administrative HTTP routes in `backend/app/main.py` consistently declare `Depends(require_admin)`:

- `GET /api/admin/me`
- `GET /api/admin/reports`
- `PATCH /api/admin/reports/{report_id}`
- `POST /api/admin/suspensions`
- `GET /api/admin/suspensions`
- `POST /api/admin/suspensions/revoke`

The admin handlers pass the authenticated principal's UUID to moderation/audit services; they do not accept an actor/admin UUID from the request body. The moderation service uses the server-side Supabase service-role credential for its REST calls. The credential must remain backend-only.

This is a positive source-level result, not an end-to-end authorization test. No real JWTs were used and no admin endpoint was called against production.

## Finding A — backend and database use separate admin authorities

Backend `require_admin` trusts the server-derived role from `OWNER_USER_ID`, with a transitional `OWNER_EMAIL` fallback when the UUID is absent.

The live database function `public.is_admin()` instead checks whether `public.profiles.role = 'admin'` for `auth.uid()`. It is `SECURITY DEFINER`, owned by `postgres`, callable by `authenticated` and `service_role`, not by `anon` or `PUBLIC`. Its current body uses schema-qualified references, but its configured search path is `public`, not empty.

This creates two authorities that can drift:
- backend admin routes can recognize an owner from environment configuration;
- RLS policies can recognize an admin from the database profile role.

**Required reconciliation:** privately confirm that the one intended owner identity is the same in the backend configuration and the live `profiles` admin row. Do not publish user UUIDs, JWTs, or secrets. Keep the backend UUID as the preferred immutable identity. Do not rely on email fallback for final production authorization.

## Finding B — latent self-promotion policy on profiles (important)

The live `profiles` table has:
- `profiles_admin`: authenticated ALL, using/check `is_admin()`;
- `profiles_select`: authenticated SELECT for self or admin;
- `profiles_update`: authenticated UPDATE with `id = auth.uid()` for both USING and WITH CHECK.

The role column defaults to `creator` and has a check constraint restricting values to `admin` or `creator`.

**Current effective protection:** read-only privilege checks confirm that `authenticated` currently has no table-level UPDATE privilege on `public.profiles` and no column-level UPDATE privilege on `role`. `anon` also has no UPDATE privilege. Therefore the self-update RLS policy is not currently usable by ordinary authenticated clients.

**Latent risk:** if a future migration grants broad UPDATE on `profiles`, the row-level `id = auth.uid()` policy by itself does not prevent a user from changing their own `role` to `admin`. RLS policies restrict rows, not individual columns.

**Required fix before granting profile UPDATE:** use explicit column-level UPDATE grants that exclude `role` and other privileged fields, and/or add a separately reviewed invariant that prevents self-service role changes. Add a regression test proving a user cannot update their own role even after ordinary profile-edit privileges are enabled. Do not simply broaden UPDATE grants.

## Finding C — live `is_admin()` hardening

The function body is narrowly scoped: it checks `auth.uid()` against `profiles.id` and `role='admin'`; no caller-supplied user ID is accepted. It is not directly exploitable from the observed definition.

Hardening opportunity: change its SECURITY DEFINER configuration to an empty search path and retain fully schema-qualified references (`public.profiles`, `auth.uid()`). Test the RLS policies that call it in a disposable PostgreSQL/Supabase-compatible fixture before proposing a forward migration. Do not change the live function or grants during this audit.

## Finding D — trigger/event-trigger EXECUTE ACLs

The live catalog confirms:
- `handle_new_user()` is an AFTER INSERT trigger on `auth.users`;
- `rls_auto_enable()` is attached to the `ensure_rls` DDL event trigger;
- `touch_assistant_conversation_updated_at()` is a row trigger on `assistant_messages`;
- `enforce_unique_user_profile_display_name()` is a row trigger on `user_profiles`.

Some trigger/event-trigger functions show default/PUBLIC EXECUTE ACLs. PostgreSQL trigger and event-trigger functions are invoked through their trigger mechanisms, not as ordinary scalar RPCs. The ACL observation alone does not establish a callable PostgREST bypass. Their bodies and attachments were inspected; no direct write or invocation was attempted.

Do not blindly revoke EXECUTE: preserve trigger/event-trigger operation, verify the exact owner and dependency behavior, and test any proposed privilege cleanup in a disposable database first. `touch_assistant_conversation_updated_at()` is not SECURITY DEFINER and already has an empty search path.

## Live evidence summary

- All inspected admin policies are attached to the expected tables and do not grant an ordinary user admin status.
- The live `profiles.role` column defaults to `creator`; check constraint allows only `admin` and `creator`.
- There is one live admin-role profile and one creator-role profile; this count does not establish which identity is the intended owner.
- `authenticated` has SELECT on `profiles`, but no UPDATE privilege at table or role-column level.
- `is_admin()` has EXECUTE for `authenticated` and `service_role`; no EXECUTE for `anon` or `PUBLIC`.
- No production SQL, grant, RLS, profile, secret, Render setting, or deployment was changed.

## Next safe steps

1. Privately reconcile the configured backend owner UUID with the intended Supabase Auth identity and the live admin profile.
2. Add a disposable test for profile self-promotion after profile-edit grants are introduced.
3. Prototype the empty-search-path hardening for `is_admin()` and validate every dependent RLS policy in isolation.
4. Add API tests for each admin route: unauthenticated → 401, authenticated non-owner → 403, confirmed owner → expected success; assert no service-role call occurs for rejected requests.
5. Keep all production grants, RLS policies, functions, and profiles unchanged until a separately reviewed forward migration is approved.
