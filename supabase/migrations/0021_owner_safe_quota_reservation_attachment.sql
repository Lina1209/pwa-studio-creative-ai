-- Harden reservation attachment: a service RPC must not bind one owner's
-- quota reservation to another owner's job or to a different generation kind.
create or replace function public.attach_generation_quota_reservation(
  p_reservation_id uuid,
  p_job_id uuid
) returns boolean
language sql
security definer
set search_path = pg_catalog, public
as $$
  update public.generation_quota_reservations r
     set job_id = p_job_id
   where r.id = p_reservation_id
     and r.job_id is null
     and r.expires_at > clock_timestamp()
     and exists (
       select 1
         from public.generation_jobs j
        where j.id = p_job_id
          and j.owner_id = r.owner_id
          and j.kind = r.kind
     )
  returning true;
$$;

revoke all on function public.attach_generation_quota_reservation(uuid,uuid)
  from public, anon, authenticated;
grant execute on function public.attach_generation_quota_reservation(uuid,uuid)
  to service_role;
