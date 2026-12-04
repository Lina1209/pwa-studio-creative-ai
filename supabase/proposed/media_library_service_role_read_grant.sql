-- PROPOSAL ONLY — do not run against production without explicit approval.
-- Live inspection on 2026-12-04 found that service_role cannot SELECT from
-- public.media_assets or public.projects. The backend media read endpoints
-- therefore need this narrow read grant before they can be enabled.
--
-- The backend authenticates the caller with Supabase Auth, then scopes every
-- media_assets query by owner_id and verifies project ownership before
-- applying project filters. The service-role key must remain server-only.
-- This grant is not for browser clients and does not grant write access.

grant select on table public.media_assets, public.projects to service_role;
