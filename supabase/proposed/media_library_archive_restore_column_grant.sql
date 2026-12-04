-- Least-privilege archive/restore permission.
-- Apply ONLY after 20261204_media_library_canonical_assets.sql has added archived_at.
-- Column-level UPDATE does not permit changing owner_id, storage_path, metadata,
-- file_name, project_id, or any other media_assets column.
begin;
grant update (archived_at) on table public.media_assets to service_role;
commit;
