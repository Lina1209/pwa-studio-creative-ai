-- Owner-admin-only manual requeue for exhausted audio cleanup jobs.
-- The API authenticates the configured studio owner; this SECURITY DEFINER RPC
-- is callable only by service_role and performs state change + audit atomically.

create or replace function public.admin_requeue_audio_cleanup(
  p_job_id uuid,
  p_actor_user_id uuid
) returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_job public.generation_jobs%rowtype;
  v_marker jsonb;
  v_now timestamptz := clock_timestamp();
begin
  if p_job_id is null or p_actor_user_id is null then
    return jsonb_build_object('status', 'invalid_request');
  end if;

  select *
    into v_job
    from public.generation_jobs j
   where j.id = p_job_id
     and j.kind in ('music', 'speech')
     and coalesce(j.settings, '{}'::jsonb) #>> '{storage_cleanup,required}' = 'true'
     and coalesce(j.settings, '{}'::jsonb) #>> '{storage_cleanup,exhausted}' = 'true'
   for update;

  if not found then
    return jsonb_build_object('status', 'not_found');
  end if;

  if exists (
    select 1
      from public.generation_worker_leases l
     where l.job_id = p_job_id
       and l.owner_id = v_job.owner_id
       and l.expires_at > v_now
  ) then
    return jsonb_build_object('status', 'lease_active');
  end if;

  v_marker := coalesce(v_job.settings, '{}'::jsonb) -> 'storage_cleanup';
  v_marker := v_marker || jsonb_build_object(
    'exhausted', false,
    'attempt_count', 0,
    'next_retry_at', v_now,
    'manual_retry_requested_at', v_now,
    'manual_retry_requested_by', p_actor_user_id
  );

  update public.generation_jobs
     set settings = coalesce(settings, '{}'::jsonb)
                    || jsonb_build_object('storage_cleanup', v_marker),
         updated_at = v_now
   where id = p_job_id
     and owner_id = v_job.owner_id;

  insert into public.admin_audit_log (
    actor_user_id, action, entity_type, entity_id, metadata
  ) values (
    p_actor_user_id,
    'audio_cleanup.manual_retry',
    'generation_job',
    p_job_id::text,
    jsonb_build_object('kind', v_job.kind, 'attempt_count_reset', true)
  );

  return jsonb_build_object(
    'status', 'queued',
    'job_id', p_job_id,
    'kind', v_job.kind,
    'next_retry_at', v_now
  );
end;
$$;

revoke all on function public.admin_requeue_audio_cleanup(uuid,uuid)
  from public, anon, authenticated;
grant execute on function public.admin_requeue_audio_cleanup(uuid,uuid)
  to service_role;
