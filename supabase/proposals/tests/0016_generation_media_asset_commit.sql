-- PROPOSAL TEST ONLY. Run after applying 0012–0016 on disposable PostgreSQL 17.
begin;

do $$
declare
  v_user_a uuid;
  v_user_b uuid;
  v_project uuid;
  v_job uuid;
  v_event uuid;
  v_created boolean;
  v_claim record;
  v_asset record;
  v_cleanup_id uuid;
  v_cleanup_repeat uuid;
  v_rejected boolean;
  v_path text;
  v_bad_path text;
  v_count integer;
begin
  select id into v_user_a from auth.users order by created_at limit 1;
  select id into v_user_b from auth.users where id<>v_user_a order by created_at limit 1;
  if v_user_a is null or v_user_b is null then
    raise exception 'Two disposable auth users are required';
  end if;

  insert into public.projects(owner_id,title)
  values(v_user_a,'__generation_media_commit_project__')
  returning id into v_project;

  select job_id,event_id,created into v_job,v_event,v_created
  from public.create_generation_job_with_outbox(
    v_user_a,v_project,'image_generation','test_provider','test_model',
    'media-commit-test-key-0001',repeat('a',64),
    jsonb_build_object('prompt','disposable only')
  );
  if v_job is null or v_event is null or v_created is distinct from true then
    raise exception 'Generation job admission failed';
  end if;

  select * into v_claim
  from public.claim_generation_jobs('media-ingestion-test-worker',1,120)
  where job_id=v_job;
  if v_claim.job_id is null or v_claim.attempt_count<>1 then
    raise exception 'Could not claim the test generation job';
  end if;

  v_path:=v_user_a::text||'/generated/33333333-3333-4333-8333-333333333333.png';
  select * into v_asset
  from public.commit_generation_media_asset(
    v_job,v_claim.attempt_count,v_claim.lease_token,v_path,
    'generated-'||left(v_job::text,8)||'.png',
    'image/png',1024,repeat('b',64)
  );

  if v_asset.asset_id is null or v_asset.created is distinct from true
     or v_asset.owner_id is distinct from v_user_a
     or v_asset.project_id is distinct from v_project
     or v_asset.file_type is distinct from 'image/png'
     or v_asset.metadata->>'moderation_status' is distinct from 'pending'
     or v_asset.metadata->>'generation_job_id' is distinct from v_job::text
     or v_asset.metadata->>'sha256' is distinct from repeat('b',64) then
    raise exception 'Generated asset receipt or owner binding is incorrect';
  end if;

  if not exists (
    select 1 from public.generation_jobs
    where id=v_job and status='succeeded'
      and result_asset_id=v_asset.asset_id
      and lease_token is null and worker_id is null
  ) then
    raise exception 'Asset commit did not atomically complete the job';
  end if;

  select count(*) into v_count
  from public.media_assets
  where metadata->>'generation_job_id'=v_job::text;
  if v_count<>1 then
    raise exception 'Expected exactly one media row for the generation job';
  end if;

  -- A second use of the now-consumed lease is rejected.
  v_rejected:=false;
  begin
    perform * from public.commit_generation_media_asset(
      v_job,v_claim.attempt_count,v_claim.lease_token,v_path,
      'generated-'||left(v_job::text,8)||'.png','image/png',1024,repeat('b',64)
    );
  exception when sqlstate '55000' then
    v_rejected:=true;
  end;
  if not v_rejected then
    raise exception 'Consumed worker lease was accepted twice';
  end if;

  -- Cross-owner path is rejected even though the caller supplied a valid lease.
  select job_id into v_job
  from public.create_generation_job_with_outbox(
    v_user_a,null,'image_generation','test_provider','test_model',
    'media-commit-test-key-0002',repeat('c',64),'{}'::jsonb
  );
  select * into v_claim
  from public.claim_generation_jobs('media-ingestion-test-worker',1,120)
  where job_id=v_job;
  v_bad_path:=v_user_b::text||'/generated/44444444-4444-4444-8444-444444444444.png';
  v_rejected:=false;
  begin
    perform * from public.commit_generation_media_asset(
      v_job,v_claim.attempt_count,v_claim.lease_token,v_bad_path,
      'generated-'||left(v_job::text,8)||'.png','image/png',1024,repeat('d',64)
    );
  exception when sqlstate '22023' then
    v_rejected:=true;
  end;
  if not v_rejected then
    raise exception 'Cross-owner object path was accepted';
  end if;

  -- A provider/user-supplied display name is not accepted.
  v_rejected:=false;
  begin
    perform * from public.commit_generation_media_asset(
      v_job,v_claim.attempt_count,v_claim.lease_token,
      v_user_a::text||'/generated/55555555-5555-4555-8555-555555555555.png',
      '../private.png','image/png',1024,repeat('e',64)
    );
  exception when sqlstate '22023' then
    v_rejected:=true;
  end;
  if not v_rejected then
    raise exception 'Untrusted generated display filename was accepted';
  end if;

  -- An exact pre-existing canonical row may be reconciled idempotently.
  select job_id into v_job
  from public.create_generation_job_with_outbox(
    v_user_a,null,'image_generation','test_provider','test_model',
    'media-commit-test-key-0003',repeat('f',64),'{}'::jsonb
  );
  select * into v_claim
  from public.claim_generation_jobs('media-ingestion-test-worker',1,120)
  where job_id=v_job;
  v_path:=v_user_a::text||'/generated/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa.png';
  insert into public.media_assets(owner_id,project_id,file_name,file_type,storage_path,metadata)
  values(
    v_user_a,null,'generated-'||left(v_job::text,8)||'.png','image/png',v_path,
    jsonb_build_object(
      'source','generation','generation_job_id',v_job::text,
      'job_attempt',v_claim.attempt_count,'sha256',repeat('1',64),
      'size_bytes',1024,'category','image','moderation_status','pending',
      'schema_version',1
    )
  )
  returning * into v_asset;

  -- Simulate a prior atomic commit whose HTTP response was lost: both the
  -- media row and its private canonical receipt already exist.
  insert into public.generation_media_asset_commits(
    job_id,asset_id,owner_id,project_id,job_attempt,object_path,
    file_name,file_type,size_bytes,sha256,category,schema_version
  ) values (
    v_job,v_asset.id,v_user_a,null,v_claim.attempt_count,v_path,
    'generated-'||left(v_job::text,8)||'.png','image/png',1024,
    repeat('1',64),'image',1
  );

  select * into v_asset
  from public.commit_generation_media_asset(
    v_job,v_claim.attempt_count,v_claim.lease_token,v_path,
    'generated-'||left(v_job::text,8)||'.png','image/png',1024,repeat('1',64)
  );
  if v_asset.created is distinct from false
     or not exists(select 1 from public.generation_jobs
                   where id=v_job and status='succeeded'
                     and result_asset_id=v_asset.asset_id) then
    raise exception 'Exact canonical media receipt was not reconciled idempotently';
  end if;

  v_rejected:=false;
  begin
    perform public.enqueue_generation_media_cleanup(v_user_a,v_path,'media_record_failed');
  exception when sqlstate '55000' then
    v_rejected:=true;
  end;
  if not v_rejected then
    raise exception 'Cleanup enqueue accepted an object referenced by a canonical media row';
  end if;

  -- User-writable media metadata must never be trusted as the canonical
  -- generation receipt. A spoofed row cannot satisfy the private mapping.
  select job_id into v_job
  from public.create_generation_job_with_outbox(
    v_user_a,null,'image_generation','test_provider','test_model',
    'media-commit-test-key-spoof',repeat('9',64),'{}'::jsonb
  );
  select * into v_claim
  from public.claim_generation_jobs('media-ingestion-test-worker',1,120)
  where job_id=v_job;
  v_path:=v_user_a::text||'/generated/abababab-abab-4bab-8bab-abababababab.png';
  insert into public.media_assets(owner_id,file_name,file_type,storage_path,metadata)
  values(
    v_user_a,'generated-'||left(v_job::text,8)||'.png','image/png',v_path,
    jsonb_build_object(
      'source','generation','generation_job_id',v_job::text,
      'job_attempt',v_claim.attempt_count,'sha256',repeat('9',64),
      'size_bytes',1024,'category','image','moderation_status','pending',
      'schema_version',1
    )
  );
  select * into v_asset
  from public.commit_generation_media_asset(
    v_job,v_claim.attempt_count,v_claim.lease_token,
    v_user_a::text||'/generated/cdcdcdcd-cdcd-4dcd-8dcd-cdcdcdcdcdcd.png',
    'generated-'||left(v_job::text,8)||'.png','image/png',1024,repeat('a',64)
  );
  if v_asset.asset_id is null or v_asset.created is distinct from true
     or v_asset.asset_id=(select id from public.media_assets
                          where storage_path=v_path)
     or not exists(select 1 from public.generation_media_asset_commits
                   where job_id=v_job and asset_id=v_asset.asset_id
                     and owner_id=v_user_a and sha256=repeat('a',64)) then
    raise exception 'User-writable metadata spoof was accepted as canonical receipt';
  end if;

  -- A conflicting pre-existing row must not consume the lease or complete the job.
  select job_id into v_job
  from public.create_generation_job_with_outbox(
    v_user_a,null,'image_generation','test_provider','test_model',
    'media-commit-test-key-0004',repeat('2',64),'{}'::jsonb
  );
  select * into v_claim
  from public.claim_generation_jobs('media-ingestion-test-worker',1,120)
  where job_id=v_job;
  v_path:=v_user_a::text||'/generated/bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb.png';
  insert into public.media_assets(owner_id,project_id,file_name,file_type,storage_path,metadata)
  values(
    v_user_a,null,'generated-'||left(v_job::text,8)||'.png','image/png',v_path,
    jsonb_build_object(
      'source','generation','generation_job_id',v_job::text,
      'job_attempt',v_claim.attempt_count,'sha256',repeat('3',64),
      'size_bytes',1024,'category','image','moderation_status','pending',
      'schema_version',1
    )
  );
  v_rejected:=false;
  begin
    perform * from public.commit_generation_media_asset(
      v_job,v_claim.attempt_count,v_claim.lease_token,v_path,
      'generated-'||left(v_job::text,8)||'.png','image/png',1024,repeat('4',64)
    );
  exception when sqlstate '55000' then
    v_rejected:=true;
  end;
  if not v_rejected or not exists(
    select 1 from public.generation_jobs
    where id=v_job and status='running' and lease_token=v_claim.lease_token
      and result_asset_id is null
  ) then
    raise exception 'Conflicting pre-existing media receipt was incorrectly accepted';
  end if;

  -- The cleanup RPC is exact-path, owner-bound and idempotent.
  v_path:=v_user_a::text||'/generated/66666666-6666-4666-8666-666666666666.png';
  v_cleanup_id:=public.enqueue_generation_media_cleanup(v_user_a,v_path,'media_record_failed');
  v_cleanup_repeat:=public.enqueue_generation_media_cleanup(v_user_a,v_path,'media_record_failed');
  if v_cleanup_id is null or v_cleanup_repeat is distinct from v_cleanup_id then
    raise exception 'Cleanup enqueue is not idempotent';
  end if;

  -- A queued path is a permanent tombstone. Legacy direct media_assets writes
  -- must not create a new reference after the worker's final reference check.
  v_rejected:=false;
  begin
    insert into public.media_assets(owner_id,file_name,file_type,storage_path,metadata)
    values(v_user_a,'generated-tombstone-test.png','image/png',v_path,'{}'::jsonb);
  exception when sqlstate '55000' then
    v_rejected:=true;
  end;
  if not v_rejected then
    raise exception 'A queued cleanup path was reusable by a direct media_assets insert';
  end if;

  v_rejected:=false;
  begin
    perform public.enqueue_generation_media_cleanup(v_user_a,'../other-user/file.png','media_record_failed');
  exception when sqlstate '22023' then
    v_rejected:=true;
  end;
  if not v_rejected then
    raise exception 'Unsafe cleanup path was accepted';
  end if;

  if not (select relrowsecurity from pg_class
             where oid='public.generation_media_asset_commits'::regclass) then
    raise exception 'Canonical generation media mapping must have RLS enabled';
  end if;
  if has_table_privilege('authenticated','public.generation_media_asset_commits','SELECT')
     or has_table_privilege('anon','public.generation_media_asset_commits','SELECT')
     or has_function_privilege('authenticated',
       'public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text)','EXECUTE') then
    raise exception 'Private canonical media mapping is exposed to browser roles';
  end if;
  if not has_table_privilege('service_role','public.generation_media_asset_commits','SELECT')
     or not has_table_privilege('service_role','public.generation_media_asset_commits','INSERT') then
    raise exception 'Service role lacks canonical mapping privileges';
  end if;

  if has_table_privilege('authenticated','public.generation_media_cleanup_jobs','SELECT')
     or has_table_privilege('anon','public.generation_media_cleanup_jobs','SELECT')
     or has_function_privilege('authenticated',
       'public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text)','EXECUTE')
     or has_function_privilege('anon',
       'public.enqueue_generation_media_cleanup(uuid,text,text)','EXECUTE') then
    raise exception 'Private cleanup table or RPC is exposed to browser roles';
  end if;

  if not has_table_privilege('service_role','public.generation_media_cleanup_jobs','SELECT')
     or not has_function_privilege('service_role',
       'public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text)','EXECUTE') then
    raise exception 'Service role lacks required private generation media privileges';
  end if;
end;
$$;

rollback;
