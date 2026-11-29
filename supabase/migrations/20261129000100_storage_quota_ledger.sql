-- Server-owned storage quota ledger. Does not enable uploads by itself.
create table if not exists public.storage_quota_entries (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null,
    bucket_id text not null check (bucket_id in ('studio-media', 'studio-exports')),
    object_path text not null,
    reserved_bytes bigint not null check (reserved_bytes > 0),
    actual_bytes bigint,
    status text not null default 'reserved'
      check (status in ('reserved', 'complete', 'released', 'rejected', 'deleted')),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    finalized_at timestamptz,
    constraint storage_quota_bucket_object_unique unique (bucket_id, object_path),
    constraint storage_quota_actual_bytes_positive
      check (actual_bytes is null or actual_bytes > 0)
);

create index if not exists storage_quota_entries_user_status_idx
  on public.storage_quota_entries (user_id, status);

alter table public.storage_quota_entries enable row level security;
revoke all on table public.storage_quota_entries from anon, authenticated;
grant select, insert, update, delete on table public.storage_quota_entries to service_role;

create or replace function public.reserve_storage_quota(
    p_user_id uuid,
    p_bucket_id text,
    p_object_path text,
    p_reserved_bytes bigint,
    p_user_quota_bytes bigint
) returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_used bigint;
    v_id uuid;
begin
    if p_user_id is null
       or p_bucket_id is null
       or p_bucket_id not in ('studio-media', 'studio-exports')
       or p_object_path is null
       or position('/' in p_object_path) < 2
       or right(p_object_path, 1) = '/'
       or position('//' in p_object_path) > 0
       or position('..' in p_object_path) > 0
       or position(chr(92) in p_object_path) > 0
       or split_part(p_object_path, '/', 1) <> p_user_id::text
       or p_reserved_bytes is null or p_reserved_bytes < 1
       or p_user_quota_bytes is null or p_user_quota_bytes < 1 then
        raise exception 'invalid storage reservation';
    end if;

    perform pg_advisory_xact_lock(hashtextextended(p_user_id::text, 0));

    select coalesce(sum(
      case when status = 'reserved' then reserved_bytes
           when status = 'complete' then actual_bytes
           when status = 'rejected' then reserved_bytes
           else 0 end
    ), 0)::bigint
      into v_used
      from public.storage_quota_entries
     where user_id = p_user_id;

    if v_used > p_user_quota_bytes
       or p_reserved_bytes > p_user_quota_bytes - v_used then
      return jsonb_build_object('allowed', false, 'used_bytes', v_used,
                                'requested_bytes', p_reserved_bytes,
                                'quota_bytes', p_user_quota_bytes);
    end if;

    insert into public.storage_quota_entries
      (user_id, bucket_id, object_path, reserved_bytes)
    values (p_user_id, p_bucket_id, p_object_path, p_reserved_bytes)
    returning id into v_id;

    return jsonb_build_object('allowed', true, 'reservation_id', v_id,
                              'used_bytes', v_used, 'quota_bytes', p_user_quota_bytes);
end;
$$;

create or replace function public.finalize_storage_quota(
    p_reservation_id uuid,
    p_actual_bytes bigint
) returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
    v_entry public.storage_quota_entries%rowtype;
begin
    select * into v_entry
      from public.storage_quota_entries
     where id = p_reservation_id
     for update;

    if not found or v_entry.status <> 'reserved' then
      return jsonb_build_object('accepted', false, 'reason', 'reservation_not_active');
    end if;

    if p_actual_bytes is null or p_actual_bytes < 1
       or p_actual_bytes > v_entry.reserved_bytes then
      update public.storage_quota_entries
         set status = 'rejected', actual_bytes = null, updated_at = now(),
             finalized_at = now()
       where id = p_reservation_id;
      return jsonb_build_object('accepted', false, 'reason', 'actual_size_exceeds_reservation',
                                'reserved_bytes', v_entry.reserved_bytes);
    end if;

    update public.storage_quota_entries
       set status = 'complete', actual_bytes = p_actual_bytes,
           updated_at = now(), finalized_at = now()
     where id = p_reservation_id;

    return jsonb_build_object('accepted', true, 'actual_bytes', p_actual_bytes);
end;
$$;

create or replace function public.release_storage_quota(p_reservation_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
    update public.storage_quota_entries
       set status = 'released', updated_at = now(), finalized_at = now()
     where id = p_reservation_id and status = 'reserved';
    return found;
end;
$$;

create or replace function public.mark_storage_object_deleted(p_bucket_id text, p_object_path text)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
    update public.storage_quota_entries
       set status = 'deleted', updated_at = now(), finalized_at = now()
     where bucket_id = p_bucket_id and object_path = p_object_path
       and status in ('complete', 'rejected');
    return found;
end;
$$;

revoke all on function public.reserve_storage_quota(uuid, text, text, bigint, bigint) from public, anon, authenticated;
revoke all on function public.finalize_storage_quota(uuid, bigint) from public, anon, authenticated;
revoke all on function public.release_storage_quota(uuid) from public, anon, authenticated;
revoke all on function public.mark_storage_object_deleted(text, text) from public, anon, authenticated;
grant execute on function public.reserve_storage_quota(uuid, text, text, bigint, bigint) to service_role;
grant execute on function public.finalize_storage_quota(uuid, bigint) to service_role;
grant execute on function public.release_storage_quota(uuid) to service_role;
grant execute on function public.mark_storage_object_deleted(text, text) to service_role;
