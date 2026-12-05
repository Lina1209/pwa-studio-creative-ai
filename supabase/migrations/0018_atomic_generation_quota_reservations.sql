-- Atomic per-owner generation quota reservations.
-- Apply only after review in an isolated Supabase staging project.
create table if not exists public.generation_quota_reservations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  kind text not null check (kind in ('image','video','speech','music')),
  job_id uuid references public.generation_jobs(id) on delete cascade,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null
);
create index if not exists generation_quota_reservations_lookup_idx
  on public.generation_quota_reservations(owner_id, kind, expires_at);
alter table public.generation_quota_reservations enable row level security;
revoke all on public.generation_quota_reservations from anon, authenticated;
grant all on public.generation_quota_reservations to service_role;

create or replace function public.reserve_generation_quota(
  p_owner_id uuid, p_kind text, p_limit integer, p_window_seconds integer
) returns jsonb
language plpgsql security definer
set search_path = pg_catalog, public
as $$
declare
  v_now timestamptz := clock_timestamp();
  v_count bigint;
  v_reservation_id uuid;
begin
  if p_owner_id is null or p_kind is null or p_kind not in ('image','video','speech','music')
     or p_limit < 1 or p_window_seconds < 1 then
    raise exception 'invalid quota reservation arguments' using errcode = '22023';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_owner_id::text || ':' || p_kind, 0));
  delete from public.generation_quota_reservations
    where owner_id = p_owner_id and kind = p_kind and expires_at <= v_now;
  select
    (select count(*) from public.generation_jobs
      where owner_id = p_owner_id and kind = p_kind
        and created_at >= v_now - make_interval(secs => p_window_seconds))
    +
    (select count(*) from public.generation_quota_reservations
      where owner_id = p_owner_id and kind = p_kind and expires_at > v_now and job_id is null)
  into v_count;
  if v_count >= p_limit then
    return jsonb_build_object('allowed', false, 'reservation_id', null);
  end if;
  insert into public.generation_quota_reservations(owner_id, kind, expires_at)
    values (p_owner_id, p_kind, v_now + make_interval(secs => p_window_seconds))
    returning id into v_reservation_id;
  return jsonb_build_object('allowed', true, 'reservation_id', v_reservation_id);
end;
$$;

create or replace function public.release_generation_quota(p_reservation_id uuid)
returns boolean
language sql security definer
set search_path = pg_catalog, public
as $$
  delete from public.generation_quota_reservations
  where id = p_reservation_id
  returning true;
$$;

create or replace function public.attach_generation_quota_reservation(
  p_reservation_id uuid, p_job_id uuid
) returns boolean
language sql security definer
set search_path = pg_catalog, public
as $$
  update public.generation_quota_reservations
     set job_id = p_job_id
   where id = p_reservation_id
  returning true;
$$;
revoke all on function public.attach_generation_quota_reservation(uuid,uuid) from public, anon, authenticated;
grant execute on function public.attach_generation_quota_reservation(uuid,uuid) to service_role;

revoke all on function public.reserve_generation_quota(uuid,text,integer,integer) from public, anon, authenticated;
revoke all on function public.release_generation_quota(uuid) from public, anon, authenticated;
grant execute on function public.reserve_generation_quota(uuid,text,integer,integer) to service_role;
grant execute on function public.release_generation_quota(uuid) to service_role;
