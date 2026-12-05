-- Atomically finalize audio cleanup metadata only while the caller still owns
-- the unexpired per-job lease. The lease row is locked for the duration of this
-- transaction, preventing a concurrent worker from reclaiming it mid-finalize.

create or replace function public.finalize_generation_worker_cleanup(
  p_job_id uuid,
  p_owner_id uuid,
  p_lease_token uuid,
  p_cleanup_marker jsonb,
  p_updated_at timestamptz default clock_timestamp()
) returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
  if p_job_id is null or p_owner_id is null or p_lease_token is null
     or p_cleanup_marker is null or jsonb_typeof(p_cleanup_marker) <> 'object' then
    return false;
  end if;

  -- Lock and validate the exact, still-live lease. A stale token cannot pass,
  -- and a competing acquire/reclaim must wait until this transaction commits.
  perform 1
    from public.generation_worker_leases l
   where l.job_id = p_job_id
     and l.owner_id = p_owner_id
     and l.lease_token = p_lease_token
     and l.expires_at > clock_timestamp()
   for update;

  if not found then
    return false;
  end if;

  update public.generation_jobs j
     set settings = coalesce(j.settings, '{}'::jsonb)
                    || jsonb_build_object('storage_cleanup', p_cleanup_marker),
         updated_at = coalesce(p_updated_at, clock_timestamp())
   where j.id = p_job_id
     and j.owner_id = p_owner_id;

  return found;
end;
$$;

revoke all on function public.finalize_generation_worker_cleanup(uuid,uuid,uuid,jsonb,timestamptz)
  from public, anon, authenticated;
grant execute on function public.finalize_generation_worker_cleanup(uuid,uuid,uuid,jsonb,timestamptz)
  to service_role;
