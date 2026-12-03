-- PROPOSAL TEST ONLY. Run after 0012, 0013, and 0014 on disposable PostgreSQL 17.
-- Entire fixture is rolled back.

begin;
do $$
declare
  v_user uuid; v_job uuid; v_event uuid; v_created boolean;
  v_claim record; v_reclaim record; v_result text; v_heartbeat timestamptz;
  v_i integer; v_ok boolean;
begin
  select id into v_user from auth.users order by created_at limit 1;
  if v_user is null then raise exception 'Missing disposable user fixture'; end if;

  select job_id,event_id,created into v_job,v_event,v_created
  from public.create_generation_job_with_outbox(
    v_user,null,'image_generation','worker_test','model',
    'worker-lease-key-0001',repeat('a',64),'{"test":"worker-lease"}'::jsonb
  );

  select * into v_claim from public.claim_generation_jobs('worker-A',1,30);
  if v_claim.job_id is distinct from v_job or v_claim.attempt_count<>1
     or v_claim.lease_token is null then
    raise exception 'Initial worker claim failed';
  end if;

  if exists(select 1 from public.claim_generation_jobs('worker-B',1,30) where job_id=v_job) then
    raise exception 'A second worker claimed an actively leased job';
  end if;

  v_heartbeat := public.heartbeat_generation_job(v_job,v_claim.lease_token,60);
  if v_heartbeat is null or v_heartbeat <= pg_catalog.clock_timestamp() then
    raise exception 'Current worker could not extend its lease';
  end if;

  -- Force expiry and reclaim. The previous worker token must be fenced out.
  update public.generation_jobs
     set lease_expires_at=pg_catalog.clock_timestamp()-interval '1 second'
   where id=v_job;
  select * into v_reclaim from public.claim_generation_jobs('worker-B',1,30);
  if v_reclaim.job_id is distinct from v_job or v_reclaim.attempt_count<>2
     or v_reclaim.lease_token=v_claim.lease_token then
    raise exception 'Expired job lease was not reclaimed with a new token';
  end if;

  v_ok := public.complete_generation_job(v_job,v_claim.lease_token);
  if v_ok then raise exception 'Stale worker completed a reclaimed job'; end if;
  v_ok := public.complete_generation_job(v_job,v_reclaim.lease_token);
  if not v_ok then raise exception 'Current worker could not complete job'; end if;

  -- Retryable failure schedules a bounded retry; non-retryable failure is terminal.
  select job_id,event_id,created into v_job,v_event,v_created
  from public.create_generation_job_with_outbox(
    v_user,null,'image_generation','worker_test','model',
    'worker-lease-key-0002',repeat('b',64),'{"test":"retry"}'::jsonb
  );
  select * into v_claim from public.claim_generation_jobs('worker-A',1,30);
  v_result := public.fail_generation_job(v_job,v_claim.lease_token,'temporary_error',true,5);
  if v_result <> 'retry_wait' then raise exception 'Retryable failure did not enter retry_wait'; end if;
  if public.heartbeat_generation_job(v_job,v_claim.lease_token,60) is not null then
    raise exception 'Old token extended a released lease';
  end if;

  update public.generation_jobs set next_attempt_at=pg_catalog.clock_timestamp()-interval '1 second'
   where id=v_job;
  select * into v_claim from public.claim_generation_jobs('worker-A',1,30);
  v_result := public.fail_generation_job(v_job,v_claim.lease_token,'permanent_error',false,5);
  if v_result <> 'failed' then raise exception 'Non-retryable failure was not terminal'; end if;

  begin
    perform * from public.claim_generation_jobs('worker',21,60);
    raise exception 'Oversized worker batch should be rejected';
  exception when sqlstate '22023' then null;
  end;
end;
$$;
rollback;
