-- PROPOSAL ONLY. Additive extension for the LIVE legacy public.media_assets table.
-- Do not apply to production until reviewed against the current schema and approved.
-- This migration preserves legacy columns and existing rows. It does not move or delete files.
--
-- Design rules:
-- 1) Record owner-scoped SHA-256 for exact-duplicate discovery; never auto-merge or delete duplicates.
-- 2) Keep storage_path as the legacy object locator; bucket_id is explicit for new uploads.
-- 3) Assets are private by default. Public sharing needs a separate reviewed flow.
-- 4) Archive and soft-delete are metadata-only; no Storage object is deleted here.
-- 5) Project and parent references must belong to the same owner.

begin;

-- Fail early with an actionable message if the live legacy contract is not present.
-- This is a guard only: it does not create or alter any legacy table.
do $$
declare
  v_table regclass := to_regclass('public.media_assets');
  v_column record;
  v_actual_type text;
begin
  if v_table is null then
    raise exception 'public.media_assets is missing; apply only after the legacy table is explicitly provisioned in the isolated test schema';
  end if;

  for v_column in
    select * from (values
      ('id', 'uuid'),
      ('owner_id', 'uuid'),
      ('project_id', 'uuid'),
      ('storage_path', 'text'),
      ('metadata', 'jsonb'),
      ('created_at', 'timestamp with time zone')
    ) as required(column_name, expected_type)
  loop
    select format_type(a.atttypid, a.atttypmod)
      into v_actual_type
    from pg_attribute a
    where a.attrelid = v_table
      and a.attname = v_column.column_name
      and a.attnum > 0
      and not a.attisdropped;

    if v_actual_type is null then
      raise exception 'public.media_assets.% is required by the canonical migration', v_column.column_name;
    end if;

    if v_actual_type <> v_column.expected_type then
      raise exception 'public.media_assets.% must be %, found %',
        v_column.column_name, v_column.expected_type, v_actual_type;
    end if;
  end loop;

  if to_regclass('public.projects') is null then
    raise exception 'public.projects is required by the canonical migration';
  end if;
  if not exists (
    select 1 from pg_attribute
    where attrelid = 'public.projects'::regclass
      and attname = 'owner_id'
      and atttypid = 'uuid'::regtype
      and attnum > 0
      and not attisdropped
  ) then
    raise exception 'public.projects.owner_id uuid is required by the canonical migration';
  end if;
end;
$$;

alter table public.media_assets
  add column if not exists asset_kind text not null default 'other',
  add column if not exists bucket_id text,
  add column if not exists mime_type text,
  add column if not exists file_size_bytes bigint,
  add column if not exists width_px integer,
  add column if not exists height_px integer,
  add column if not exists duration_ms bigint,
  add column if not exists sha256 text,
  add column if not exists parent_asset_id uuid,
  add column if not exists version_group_id uuid,
  add column if not exists source_kind text not null default 'legacy',
  add column if not exists provenance jsonb not null default '{}'::jsonb,
  add column if not exists rights_status text not null default 'unknown',
  add column if not exists visibility text not null default 'private',
  add column if not exists archived_at timestamptz,
  add column if not exists deleted_at timestamptz;

do $$
begin
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_asset_kind_check') then
    alter table public.media_assets add constraint media_assets_asset_kind_check
      check (asset_kind in ('image','video','audio','music','voice','document','text','3d_model','other'));
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_bucket_id_check') then
    alter table public.media_assets add constraint media_assets_bucket_id_check
      check (bucket_id is null or bucket_id in ('studio-media','studio-exports'));
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_file_size_bytes_check') then
    alter table public.media_assets add constraint media_assets_file_size_bytes_check
      check (file_size_bytes is null or file_size_bytes >= 0);
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_dimensions_check') then
    alter table public.media_assets add constraint media_assets_dimensions_check
      check ((width_px is null or width_px > 0) and (height_px is null or height_px > 0));
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_duration_ms_check') then
    alter table public.media_assets add constraint media_assets_duration_ms_check
      check (duration_ms is null or duration_ms >= 0);
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_sha256_check') then
    alter table public.media_assets add constraint media_assets_sha256_check
      check (sha256 is null or sha256 ~ '^[0-9a-f]{64}$');
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_source_kind_check') then
    alter table public.media_assets add constraint media_assets_source_kind_check
      check (source_kind in ('legacy','upload','generated','imported','derived','recorded'));
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_rights_status_check') then
    alter table public.media_assets add constraint media_assets_rights_status_check
      check (rights_status in ('unknown','user_owned','licensed','public_domain','generated','restricted'));
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_visibility_check') then
    alter table public.media_assets add constraint media_assets_visibility_check
      check (visibility in ('private','unlisted','public'));
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_archive_delete_check') then
    alter table public.media_assets add constraint media_assets_archive_delete_check
      check (archived_at is null or deleted_at is null);
  end if;
  if not exists (select 1 from pg_constraint where conrelid = 'public.media_assets'::regclass and conname='media_assets_parent_asset_id_fkey') then
    alter table public.media_assets add constraint media_assets_parent_asset_id_fkey
      foreign key (parent_asset_id) references public.media_assets(id) on delete restrict;
  end if;
end $$;

-- The upload-complete retry path also needs a DB-level uniqueness guard.
-- Abort safely rather than silently choosing a row if legacy duplicates exist.
do $$
begin
  if exists (
    select 1
    from public.media_assets
    where storage_path is not null
    group by owner_id, storage_path
    having count(*) > 1
  ) then
    raise exception 'duplicate owner/storage_path rows exist; reconcile before adding media asset uniqueness';
  end if;
end $$;

create unique index if not exists uq_media_assets_owner_storage_path
  on public.media_assets(owner_id, storage_path)
  where storage_path is not null;

create index if not exists idx_media_assets_owner_project_created
  on public.media_assets(owner_id, project_id, created_at desc);
create index if not exists idx_media_assets_parent
  on public.media_assets(parent_asset_id) where parent_asset_id is not null;
create index if not exists idx_media_assets_version_group
  on public.media_assets(owner_id, version_group_id) where version_group_id is not null;
-- Non-unique by design: exact duplicates remain separately owned records until
-- the user explicitly chooses how to handle them. Never auto-delete a second upload.
-- Transitional index for the current API, which stores verified hashes in legacy JSON metadata.
create index if not exists idx_media_assets_owner_metadata_sha256
  on public.media_assets(owner_id, (metadata ->> 'sha256'))
  where metadata ? 'sha256';

create index if not exists idx_media_assets_owner_sha256
  on public.media_assets(owner_id, sha256)
  where sha256 is not null and deleted_at is null;

-- Invoker-security trigger: authenticated users can only see their own projects/assets
-- under the existing RLS policies; service-role writes are still checked by this trigger.
create or replace function public.enforce_media_asset_owner_references()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
declare
  v_project_owner uuid;
  v_parent_owner uuid;
begin
  if new.project_id is not null then
    select p.owner_id into v_project_owner
    from public.projects p
    where p.id = new.project_id;

    if v_project_owner is null or v_project_owner <> new.owner_id then
      raise exception 'project does not belong to media asset owner'
        using errcode = '23514';
    end if;
  end if;

  if new.parent_asset_id is not null then
    select a.owner_id into v_parent_owner
    from public.media_assets a
    where a.id = new.parent_asset_id;

    if v_parent_owner is null or v_parent_owner <> new.owner_id then
      raise exception 'parent asset does not belong to media asset owner'
        using errcode = '23514';
    end if;
    if new.parent_asset_id = new.id then
      raise exception 'media asset cannot be its own parent'
        using errcode = '23514';
    end if;
  end if;

  return new;
end;
$$;

drop trigger if exists trg_media_assets_owner_references on public.media_assets;
create trigger trg_media_assets_owner_references
before insert or update of owner_id, project_id, parent_asset_id
on public.media_assets
for each row execute function public.enforce_media_asset_owner_references();

comment on column public.media_assets.sha256 is
  'Lowercase SHA-256 of verified uploaded bytes; never trust a client-supplied hash.';
comment on column public.media_assets.storage_path is
  'Legacy-compatible private Storage object path. Never expose in public API responses.';
comment on column public.media_assets.parent_asset_id is
  'Same-owner source asset for a derived output or a new version; source is retained.';
comment on column public.media_assets.provenance is
  'Private provenance metadata; do not include prompts or provider secrets in public serializers.';

commit;
