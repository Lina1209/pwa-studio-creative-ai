-- Per-job fencing lease for background audio cleanup reconciliation.
-- Apply only in disposable PostgreSQL / reviewed staging; never run against production automatically.

create table if not exists public.generation_worker_leases (
  job_id uuid primary key references public.generation_jobs(id) on delete cascade,
  owner_id uuid not null,
  lease_token uuid not null unique default gen_random_uuid(),
  worker_id text not null check (length(worker_id) between 1 and 128),
  acquired_at timestamptz not null default clock_timestamp(),
  expires_at timestamptz not null
);

create index if not exists generation_worker_leases_expiry_idx
  on public.generation_worker_leases(expires_at);

alter table public.generation_worker_leases enable row level security;
revoke all on public.generation_worker_leases from anon, authenticated;
grant all on public.generation_worker_leases to service_role;

create or replace function public.acquire_generation_worker_lease(
  p_job_id uuid,
  p_owner_id uuid,
  p_worker_id text,
  p_ttl_seconds integer default 120
) returns uuid
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_token uuid;
begin
  if p_job_id is null or p_owner_id is null
     or p_worker_id is null or length(p_worker_id) < 1 or length(p_worker_id) > 128
     or p_ttl_seconds < 15 or p_ttl_seconds > 3600 then
    raise exception 'invalid worker lease arguments' using errcode = '22023';
  end if;

  insert into public.generation_worker_leases
    (job_id, owner_id, worker_id, acquired_at, expires_at)
  select p_job_id, p_owner_id, p_worker_id, clock_timestamp(),
         clock_timestamp() + make_interval(secs => p_ttl_seconds)
   where exists (
     select 1 from public.generation_jobs j
      where j.id = p_job_id and j.owner_id = p_owner_id
   )
  on conflict (job_id) do update
    set owner_id = excluded.owner_id,
        lease_token = gen_random_uuid(),
        worker_id = excluded.worker_id,
        acquired_at = clock_timestamp(),
        expires_at = clock_timestamp() + make_interval(secs => p_ttl_seconds)
    where generation_worker_leases.expires_at <= clock_timestamp()
      and generation_worker_leases.owner_id = excluded.owner_id
  returning lease_token into v_token;

  return v_token;
end;
$$;

create or replace function public.release_generation_worker_lease(
  p_job_id uuid,
  p_owner_id uuid,
  p_lease_token uuid
) returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  if p_job_id is null or p_owner_id is null or p_lease_token is null then
    return false;
  end if;
  delete from public.generation_worker_leases
   where job_id = p_job_id
     and owner_id = p_owner_id
     and lease_token = p_lease_token;
  return found;
end;
$$;

revoke all on function public.acquire_generation_worker_lease(uuid,uuid,text,integer)
  from public, anon, authenticated;
revoke all on function public.release_generation_worker_lease(uuid,uuid,uuid)
  from public, anon, authenticated;
grant execute on function public.acquire_generation_worker_lease(uuid,uuid,text,integer)
  to service_role;
grant execute on function public.release_generation_worker_lease(uuid,uuid,uuid)
  to service_role;
