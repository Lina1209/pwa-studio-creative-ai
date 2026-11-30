-- PROPOSAL TEST ONLY. Run on a disposable Supabase/PostgreSQL 17 database
-- after applying the proposal migration in that disposable database.
-- This script rolls back all fixture rows and performs no production operation.

begin;

do $$
declare
  v_user_a uuid;
  v_user_b uuid;
  v_project_a uuid;
  v_project_b uuid;
  v_job uuid;
  v_event uuid;
  v_created boolean;
  v_repeat_job uuid;
  v_repeat_event uuid;
  v_repeat_created boolean;
  v_count integer;
  v_rejected boolean := false;
begin
  select id into v_user_a from auth.users order by created_at limit 1;
  select id into v_user_b from auth.users where id <> v_user_a order by created_at limit 1;

  if v_user_a is null or v_user_b is null then
    raise exception 'Test requires two disposable auth.users fixtures';
  end if;

  insert into public.projects(owner_id,title)
  values(v_user_a,'__generation_job_test_a__')
  returning id into v_project_a;

  insert into public.projects(owner_id,title)
  values(v_user_b,'__generation_job_test_b__')
  returning id into v_project_b;

  select job_id,event_id,created
    into v_job,v_event,v_created
  from public.create_generation_job_with_outbox(
    v_user_a,v_project_a,'image_generation','test_provider','test_model',
    'test-idempotency-key-0001',
    repeat('a',64),
    jsonb_build_object('prompt','disposable test')
  );

  if v_job is null or v_event is null or v_created is distinct from true then
    raise exception 'First admission did not create exactly one job and event';
  end if;

  select job_id,event_id,created
    into v_repeat_job,v_repeat_event,v_repeat_created
  from public.create_generation_job_with_outbox(
    v_user_a,v_project_a,'image_generation','test_provider','test_model',
    'test-idempotency-key-0001',
    repeat('a',64),
    jsonb_build_object('prompt','disposable test')
  );

  if v_repeat_job is distinct from v_job
     or v_repeat_event is distinct from v_event
     or v_repeat_created is distinct from false then
    raise exception 'Idempotent replay did not return the original job/event';
  end if;

  select count(*) into v_count
  from public.outbox_events
  where aggregate_id=v_job and event_type='generation_job.created';

  if v_count <> 1 then
    raise exception 'Expected exactly one outbox event, found %',v_count;
  end if;

  begin
    perform * from public.create_generation_job_with_outbox(
      v_user_a,v_project_a,'image_generation','test_provider','test_model',
      'test-idempotency-key-0001',
      repeat('b',64),
      jsonb_build_object('prompt','changed request')
    );
  exception when sqlstate '22023' then
    v_rejected := true;
  end;

  if not v_rejected then
    raise exception 'Changed request reused an idempotency key without rejection';
  end if;

  -- Even if a caller accidentally reuses the original hash, a different
  -- canonical snapshot must not be accepted under the same idempotency key.
  v_rejected := false;
  begin
    perform * from public.create_generation_job_with_outbox(
      v_user_a,v_project_a,'image_generation','test_provider','test_model',
      'test-idempotency-key-0001',
      repeat('a',64),
      jsonb_build_object('prompt','different snapshot, same hash')
    );
  exception when sqlstate '22023' then
    v_rejected := true;
  end;

  if not v_rejected then
    raise exception 'Changed request snapshot reused an idempotency key without rejection';
  end if;

  v_rejected := false;
  begin
    perform * from public.create_generation_job_with_outbox(
      v_user_a,v_project_b,'image_generation','test_provider','test_model',
      'test-cross-owner-project-0001',
      repeat('c',64),
      '{}'::jsonb
    );
  exception when foreign_key_violation then
    v_rejected := true;
  end;

  if not v_rejected then
    raise exception 'Cross-owner project assignment was not rejected by the composite FK';
  end if;

  -- A replay must fail closed if the durable event was removed; returning
  -- a successful receipt with a NULL event would strand the job forever.
  delete from public.outbox_events where aggregate_id=v_job
    and event_type='generation_job.created';
  v_rejected := false;
  begin
    perform * from public.create_generation_job_with_outbox(
      v_user_a,v_project_a,'image_generation','test_provider','test_model',
      'test-idempotency-key-0001',
      repeat('a',64),
      jsonb_build_object('prompt','disposable test')
    );
  exception when sqlstate '55000' then
    v_rejected := true;
  end;

  if not v_rejected then
    raise exception 'Replay silently accepted a job whose outbox event is missing';
  end if;

  -- Deleting a project must detach the optional project reference without
  -- deleting the generation job or changing its owner.
  delete from public.projects where id=v_project_a;

  if exists (
    select 1 from public.generation_jobs
    where id=v_job and (project_id is not null or user_id is distinct from v_user_a)
  ) then
    raise exception 'Deleting a project did not safely detach the generation job';
  end if;
end;
$$;

rollback;
