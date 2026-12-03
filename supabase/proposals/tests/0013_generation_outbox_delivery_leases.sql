-- PROPOSAL TEST ONLY. Run after 0012 and 0013 on disposable PostgreSQL 17.
-- Entire fixture is rolled back.

begin;

do $$
declare
  v_user uuid;
  v_job_a uuid;
  v_job_b uuid;
  v_event_a uuid;
  v_event_b uuid;
  v_created boolean;
  v_claim record;
  v_claim2 record;
  v_reclaimed record;
  v_retry record;
  v_result text;
  v_i integer;
  v_stale_ack boolean;
  v_current_ack boolean;
begin
  select id into v_user from auth.users order by created_at limit 1;
  if v_user is null then
    raise exception 'Test requires one disposable auth.users fixture';
  end if;

  select job_id,event_id,created into v_job_a,v_event_a,v_created
  from public.create_generation_job_with_outbox(
    v_user,null,'image_generation','lease_test','model',
    'lease-outbox-key-0001',repeat('1',64),'{"case":"lease-a"}'::jsonb
  );
  select job_id,event_id,created into v_job_b,v_event_b,v_created
  from public.create_generation_job_with_outbox(
    v_user,null,'image_generation','lease_test','model',
    'lease-outbox-key-0002',repeat('2',64),'{"case":"lease-b"}'::jsonb
  );

  -- First claim obtains a fresh lease and increments attempts exactly once.
  select * into v_claim
  from public.claim_generation_outbox_events(1,30);
  if v_claim.event_id is null or v_claim.lease_token is null
     or v_claim.delivery_attempts <> 1 then
    raise exception 'Initial claim did not issue a token and attempt 1';
  end if;

  -- A second claim must not return the still-leased first event.
  select * into v_claim2
  from public.claim_generation_outbox_events(1,30);
  if v_claim2.event_id is null or v_claim2.event_id=v_claim.event_id then
    raise exception 'Concurrent-style second claim returned an already leased event';
  end if;

  -- Simulate dispatcher crash: expire the first lease, then reclaim it.
  update public.outbox_events
     set lease_expires_at=pg_catalog.clock_timestamp()-interval '1 second'
   where id=v_claim.outbox_id;
  select * into v_reclaimed
  from public.claim_generation_outbox_events(1,30);
  if v_reclaimed.event_id is distinct from v_claim.event_id
     or v_reclaimed.lease_token is null
     or v_reclaimed.lease_token=v_claim.lease_token
     or v_reclaimed.delivery_attempts <> 2 then
    raise exception 'Expired lease was not reclaimed with a fresh fencing token';
  end if;

  select public.ack_generation_outbox_event(v_claim.outbox_id,v_claim.lease_token)
    into v_stale_ack;
  if v_stale_ack then
    raise exception 'Stale lease token acknowledged an event after reclaim';
  end if;

  select public.ack_generation_outbox_event(v_reclaimed.outbox_id,v_reclaimed.lease_token)
    into v_current_ack;
  if not v_current_ack then
    raise exception 'Current lease token could not acknowledge the event';
  end if;

  -- Exercise retry scheduling, then force the due time forward in this
  -- disposable transaction and drive the event to the attempt limit.
  -- The second event is already leased by v_claim2. Use that live lease
  -- directly for the retry path instead of claiming it again while its lease
  -- is still active. This also ensures the retry test exercises the exact
  -- token that the dispatcher currently owns.
  v_retry := v_claim2;

  v_result := public.retry_generation_outbox_event(
    v_retry.outbox_id,v_retry.lease_token,'temporary_provider_error',10
  );
  if v_result <> 'retry_scheduled' then
    raise exception 'Retry did not schedule: %',v_result;
  end if;

  if exists (
    select 1 from public.claim_generation_outbox_events(1,30)
    where event_id=v_retry.event_id
  ) then
    raise exception 'Event was reclaimed before retry backoff elapsed';
  end if;

  for v_i in 2..8 loop
    update public.outbox_events
       set available_at=pg_catalog.clock_timestamp()-interval '1 second'
     where id=v_retry.outbox_id;
    select * into v_retry
    from public.claim_generation_outbox_events(1,30);
    if v_retry.event_id is null or v_retry.delivery_attempts <> v_i then
      raise exception 'Expected attempt %, got %',v_i,v_retry.delivery_attempts;
    end if;
    v_result := public.retry_generation_outbox_event(
      v_retry.outbox_id,v_retry.lease_token,'temporary_provider_error',10
    );
    if v_i < 8 and v_result <> 'retry_scheduled' then
      raise exception 'Attempt % should schedule retry, got %',v_i,v_result;
    end if;
    if v_i = 8 and v_result <> 'dead_letter' then
      raise exception 'Attempt 8 should dead-letter, got %',v_result;
    end if;
  end loop;

  if not exists (
    select 1 from public.outbox_events
    where id=v_retry.outbox_id and dead_letter_at is not null
      and published_at is null and lease_token is null
  ) then
    raise exception 'Exhausted event was not safely dead-lettered';
  end if;

  begin
    perform * from public.claim_generation_outbox_events(101,30);
    raise exception 'Oversized batch size should be rejected';
  exception when sqlstate '22023' then
    null;
  end;
end;
$$;

rollback;
