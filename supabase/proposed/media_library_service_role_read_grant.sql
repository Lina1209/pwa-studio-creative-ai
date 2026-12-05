-- PROPOSAL ONLY — do not run against production without explicit approval.
-- Live inspection on 2026-12-04 found that service_role has no SELECT or INSERT
-- privileges on public.media_assets and no SELECT on public.projects. The
-- backend needs SELECT for owner-scoped reads/project checks and INSERT only
-- for registering verified uploads. It does not need UPDATE or DELETE.
--
-- The backend authenticates the caller with Supabase Auth, then scopes every
-- media_assets query by owner_id and verifies project ownership before
-- applying project filters. The service-role key must remain server-only.
-- These narrow grants are not for browser clients. No UPDATE or DELETE is granted.

grant select on table public.media_assets, public.projects to service_role;
grant insert on table public.media_assets to service_role;
