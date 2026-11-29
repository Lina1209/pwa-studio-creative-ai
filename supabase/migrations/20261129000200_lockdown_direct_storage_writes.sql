-- Close the legacy direct-client write path before enabling quota-enforced uploads.
-- This intentionally leaves owner-scoped reads intact. A server-mediated upload
-- and deletion API must exist before client write access is reintroduced.
--
-- The legacy migrations 0002_storage_and_moderation.sql and
-- 0005_cloud_projects_and_storage.sql created these policies. They allowed
-- authenticated users to bypass the server-owned storage quota ledger.

drop policy if exists "Users upload own studio media" on storage.objects;
drop policy if exists "Users update own studio media" on storage.objects;
drop policy if exists "Users delete own studio media" on storage.objects;

-- Do not add client INSERT/UPDATE/DELETE policies here. The service_role
-- backend performs privileged storage operations only after authorization,
-- quota reservation, byte-signature validation, and trusted-size finalization.
