-- Durable, per-owner idempotency and recovery ledger for private media uploads.
-- This migration is additive; it does not modify or delete existing media assets.

create table if not exists public.media_upload_operations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  idempotency_key text not null check (length(idempotency_key) between 8 and 128),
  fingerprint text not null check (fingerprint ~ '^[0-9a-f]{64}$'),
  object_path text not null unique,
  file_name text not null,
  file_type text not null,
  project_id uuid,
  size_bytes bigint not null check (size_bytes > 0),
  category text not null check (category in ('image', 'audio', 'video')),
  state text not null default 'uploading'
    check (state in ('uploading', 'reconcile_required', 'completed', 'failed')),
  media_asset_id uuid references public.media_assets(id) on delete set null,
  attempts integer not null default 1 check (attempts > 0),
  last_error_code text,
  lease_token uuid,
  lease_expires_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (owner_id, idempotency_key)
);

-- Prevent a live upload and recovery worker from creating duplicate metadata
-- rows for the same private object. Fail closed if historical duplicates exist.
do $migration$
declare
  duplicate_paths bigint;
begin
  select count(*) into duplicate_paths
  from (
    select owner_id, storage_path
    from public.media_assets
    group by owner_id, storage_path
    having count(*) > 1
  ) as duplicates;
  if duplicate_paths > 0 then
    raise exception 'Cannot enforce unique media object paths: % duplicate owner/storage_path pairs exist. Resolve them before applying migration 0026.', duplicate_paths;
  end if;
end $migration$;

create unique index if not exists media_assets_owner_storage_path_unique_idx
  on public.media_assets(owner_id, storage_path);

create index if not exists media_upload_operations_recovery_idx
  on public.media_upload_operations(state, updated_at)
  where state in ('uploading', 'reconcile_required');

create index if not exists media_upload_operations_owner_created_idx
  on public.media_upload_operations(owner_id, created_at desc);

alter table public.media_upload_operations enable row level security;
revoke all on public.media_upload_operations from anon, authenticated;
grant select, insert, update on public.media_upload_operations to service_role;

create or replace function public.reserve_media_upload(
  p_owner_id uuid,
  p_idempotency_key text,
  p_fingerprint text,
  p_object_path text,
  p_file_name text,
  p_file_type text,
  p_project_id uuid,
  p_size_bytes bigint,
  p_category text
)
returns table (
  operation_id uuid,
  state text,
  object_path text,
  media_asset_id uuid,
  created boolean
)
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_created boolean := false;
  v_existing public.media_upload_operations%rowtype;
begin
  if p_owner_id is null
     or p_idempotency_key is null
     or length(p_idempotency_key) < 8
     or length(p_idempotency_key) > 128
     or p_fingerprint !~ '^[0-9a-f]{64}$'
     or p_object_path is null
     or p_size_bytes < 1
     or p_category not in ('image', 'audio', 'video') then
    raise exception using errcode = '22023', message = 'invalid_media_upload_reservation';
  end if;

  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended(p_owner_id::text || ':' || p_idempotency_key, 0)
  );

  insert into public.media_upload_operations (
    owner_id, idempotency_key, fingerprint, object_path, file_name,
    file_type, project_id, size_bytes, category
  ) values (
    p_owner_id, p_idempotency_key, p_fingerprint, p_object_path, p_file_name,
    p_file_type, p_project_id, p_size_bytes, p_category
  )
  on conflict (owner_id, idempotency_key) do nothing
  returning id into operation_id;

  v_created := found;

  select m.* into v_existing
  from public.media_upload_operations as m
  where m.owner_id = p_owner_id
    and m.idempotency_key = p_idempotency_key;

  if v_existing.fingerprint <> p_fingerprint then
    raise exception using errcode = '22023', message = 'idempotency_key_conflict';
  end if;

  return query
  select v_existing.id, v_existing.state, v_existing.object_path,
         v_existing.media_asset_id, v_created;
end;
$$;

create or replace function public.set_media_upload_state(
  p_owner_id uuid,
  p_idempotency_key text,
  p_state text,
  p_media_asset_id uuid default null,
  p_error_code text default null,
  p_lease_token uuid default null
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_updated integer;
begin
  if p_state not in ('reconcile_required', 'completed', 'failed') then
    raise exception using errcode = '22023', message = 'invalid_media_upload_state';
  end if;
  if p_state = 'completed' and p_media_asset_id is null then
    raise exception using errcode = '22023', message = 'media_asset_id_required';
  end if;

  update public.media_upload_operations as m
  set state = p_state,
      media_asset_id = coalesce(p_media_asset_id, m.media_asset_id),
      last_error_code = left(coalesce(p_error_code, ''), 64),
      lease_token = null,
      lease_expires_at = null,
      updated_at = now()
  where m.owner_id = p_owner_id
    and m.idempotency_key = p_idempotency_key
    and (
      (p_lease_token is null and m.lease_token is null)
      or m.lease_token = p_lease_token
    )
    and m.state <> 'completed';

  get diagnostics v_updated = row_count;
  return v_updated = 1;
end;
$$;

create or replace function public.claim_stale_media_uploads(
  p_before timestamptz,
  p_lease_seconds integer default 300,
  p_limit integer default 25
)
returns table (
  owner_id uuid,
  idempotency_key text,
  object_path text,
  file_name text,
  file_type text,
  project_id uuid,
  size_bytes bigint,
  category text,
  lease_token uuid
)
language sql
security definer
set search_path = ''
as $$
  with candidates as (
    select m.id
    from public.media_upload_operations as m
    where m.state in ('uploading', 'reconcile_required')
      and m.updated_at < p_before
      and (m.lease_expires_at is null or m.lease_expires_at < now())
    order by m.updated_at asc
    for update skip locked
    limit least(greatest(coalesce(p_limit, 25), 1), 100)
  ),
  claimed as (
    update public.media_upload_operations as m
    set state = 'reconcile_required',
        lease_token = gen_random_uuid(),
        lease_expires_at = now() + make_interval(secs => greatest(coalesce(p_lease_seconds, 300), 60)),
        attempts = m.attempts + 1,
        updated_at = now()
    from candidates as c
    where m.id = c.id
    returning m.owner_id, m.idempotency_key, m.object_path, m.file_name,
              m.file_type, m.project_id, m.size_bytes, m.category, m.lease_token
  )
  select * from claimed;
$$;

revoke all on function public.reserve_media_upload(uuid, text, text, text, text, text, uuid, bigint, text)
  from public, anon, authenticated;
revoke all on function public.set_media_upload_state(uuid, text, text, uuid, text, uuid)
  from public, anon, authenticated;
revoke all on function public.claim_stale_media_uploads(timestamptz, integer, integer)
  from public, anon, authenticated;

grant execute on function public.reserve_media_upload(uuid, text, text, text, text, text, uuid, bigint, text)
  to service_role;
grant execute on function public.set_media_upload_state(uuid, text, text, uuid, text, uuid)
  to service_role;
grant execute on function public.claim_stale_media_uploads(timestamptz, integer, integer)
  to service_role;
