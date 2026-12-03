-- PROPOSAL TEST ONLY. Run after 0012–0017 on disposable PostgreSQL 17.
begin;

do $$
declare
  v_owner uuid;
  v_path text;
  v_id uuid;
  v_claim record;
  v_second record;
  v_status text;
  v_expiry timestamptz;
  v_rejected boolean;
  i integer;
begin
  select id into v_owner from auth.users order by created_at limit 1;
  v_path:=v_owner::text||'/generated/77777777-7777-4777-8777-777777777777.png';
  v_id:=public.enqueue_generation_media_cleanup(v_owner,v_path,'media_record_failed');

  select * into v_claim
  from public.claim_generation_media_cleanup_jobs('cleanup-worker-a',1,120)
  where cleanup_job_id=v_id;
  if v_claim.cleanup_job_id is null or v_claim.attempt_count<>1
     or v_claim.lease_token is null then
    raise exception 'Cleanup job was not claimed with a lease';
  end if;

  v_expiry:=public.heartbeat_generation_media_cleanup(v_id,v_claim.lease_token,120);
  if v_expiry is null then
    raise exception 'Current cleanup lease heartbeat failed';
  end if;

  if public.complete_generation_media_cleanup(v_id,gen_random_uuid()) then
    raise exception 'Stale cleanup token completed a job';
  end if;

  v_status:=public.fail_generation_media_cleanup(
    v_id,v_claim.lease_token,'storage_timeout',true,1
  );
  if v_status is distinct from 'retry' then
    raise exception 'Retryable cleanup failure did not enter retry state';
  end if;

  update public.generation_media_cleanup_jobs
     set next_attempt_at=clock_timestamp()-interval '1 second'
   where id=v_id;
  select * into v_second
  from public.claim_generation_media_cleanup_jobs('cleanup-worker-b',1,120)
  where cleanup_job_id=v_id;
  if v_second.cleanup_job_id is null or v_second.attempt_count<>2
     or v_second.lease_token=v_claim.lease_token then
    raise exception 'Retry did not receive a fresh fenced lease';
  end if;

  if not public.complete_generation_media_cleanup(v_id,v_second.lease_token) then
    raise exception 'Current cleanup lease could not complete';
  end if;
  if not exists (
    select 1 from public.generation_media_cleanup_jobs
    where id=v_id and status='completed' and lease_token is null
  ) then
    raise exception 'Cleanup completion state is inconsistent';
  end if;

  -- Repeated transient failures are capped at eight claims and dead-lettered.
  v_path:=v_owner::text||'/generated/88888888-8888-4888-8888-888888888888.png';
  v_id:=public.enqueue_generation_media_cleanup(v_owner,v_path,'media_record_failed');
  for i in 1..8 loop
    update public.generation_media_cleanup_jobs
       set next_attempt_at=clock_timestamp()-interval '1 second'
     where id=v_id and status in ('pending','retry');
    select * into v_claim
    from public.claim_generation_media_cleanup_jobs('cleanup-dead-letter-worker',1,120)
    where cleanup_job_id=v_id;
    if v_claim.cleanup_job_id is null or v_claim.attempt_count<>i then
      raise exception 'Unexpected cleanup attempt count at iteration %',i;
    end if;
    v_status:=public.fail_generation_media_cleanup(
      v_id,v_claim.lease_token,'storage_unavailable',true,1
    );
  end loop;
  if v_status is distinct from 'dead_letter' then
    raise exception 'Cleanup job was not dead-lettered at attempt limit';
  end if;

  -- Expired lease is recovered and re-claimed with a different token.
  v_path:=v_owner::text||'/generated/99999999-9999-4999-8999-999999999999.png';
  v_id:=public.enqueue_generation_media_cleanup(v_owner,v_path,'media_record_failed');
  select * into v_claim
  from public.claim_generation_media_cleanup_jobs('cleanup-expiry-worker-a',1,120)
  where cleanup_job_id=v_id;
  update public.generation_media_cleanup_jobs
     set lease_expires_at=clock_timestamp()-interval '1 second'
   where id=v_id;
  select * into v_second
  from public.claim_generation_media_cleanup_jobs('cleanup-expiry-worker-b',1,120)
  where cleanup_job_id=v_id;
  if v_second.cleanup_job_id is null or v_second.attempt_count<>2
     or v_second.lease_token=v_claim.lease_token then
    raise exception 'Expired cleanup lease was not safely reclaimed';
  end if;

  -- An existing media reference must prevent enqueue altogether. A queued
  -- path is a permanent tombstone, so a later direct insert is rejected by
  -- the media_assets trigger rather than being raced against Storage deletion.
  v_path:=v_owner::text||'/generated/aaaaaaaa-1111-4111-8111-aaaaaaaaaaaa.png';
  insert into public.media_assets(owner_id,file_name,file_type,storage_path,metadata)
  values(v_owner,'generated-reference-test.png','image/png',v_path,'{}'::jsonb);
  v_rejected:=false;
  begin
    perform public.enqueue_generation_media_cleanup(v_owner,v_path,'media_record_failed');
  exception when sqlstate '55000' then
    v_rejected:=true;
  end;
  if not v_rejected then
    raise exception 'Cleanup enqueue accepted a path already referenced by media_assets';
  end if;
  if exists(
    select 1 from public.generation_media_cleanup_jobs where object_path=v_path
  ) then
    raise exception 'A referenced media object was inserted into the cleanup queue';
  end if;

  if has_table_privilege('authenticated','public.generation_media_cleanup_jobs','SELECT')
     or has_function_privilege('authenticated',
       'public.claim_generation_media_cleanup_jobs(text,integer,integer)','EXECUTE')
     or has_function_privilege('anon',
       'public.complete_generation_media_cleanup(uuid,uuid)','EXECUTE') then
    raise exception 'Cleanup queue or RPC is exposed to browser roles';
  end if;
  if not has_function_privilege('service_role',
       'public.claim_generation_media_cleanup_jobs(text,integer,integer)','EXECUTE') then
    raise exception 'Service role cannot claim cleanup jobs';
  end if;
end;
$$;

rollback;
