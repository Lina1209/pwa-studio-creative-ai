-- PROPOSED ONLY. Apply only to a disposable PostgreSQL 17 fixture.
-- Submit workers claim only generation.submit; reconciliation events are isolated for a separate worker.
-- Durable worker leases are not permission to blindly repeat a provider request:
-- the worker must use provider idempotency and route ambiguous outcomes to reconciliation.

alter table public.generation_outbox
  add column if not exists available_at timestamptz not null default now();

alter table public.customer_generation_jobs
  add column if not exists provider_job_id text,
  add column if not exists provider_status text;
alter table public.customer_generation_jobs
  drop constraint if exists customer_generation_jobs_provider_status_check;
alter table public.customer_generation_jobs
  add constraint customer_generation_jobs_provider_status_check
  check (provider_status is null or provider_status in (
    'accepted','running','succeeded','failed','cancelled','unknown'
  ));

alter table public.generation_outbox
  drop constraint if exists generation_outbox_event_type_check;
alter table public.generation_outbox
  add constraint generation_outbox_event_type_check
  check (event_type in ('generation.submit','generation.reconcile'));

create or replace function public.claim_generation_outbox(
  p_worker_id text,
  p_limit integer default 1,
  p_lease_seconds integer default 60,
  p_allow_expired_reclaim boolean default false,
  p_event_type text default null
) returns table(
  outbox_id uuid, job_id uuid, event_type text, event_key text,
  lease_owner text, fencing_token bigint, attempt integer, lease_expires_at timestamptz
)
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
begin
  if p_worker_id is null or length(btrim(p_worker_id)) not between 1 and 128
    or p_limit is null or p_limit<1 or p_limit>50
    or p_lease_seconds is null or p_lease_seconds<10 or p_lease_seconds>900
    or p_allow_expired_reclaim is null
    or (p_event_type is not null and p_event_type not in ('generation.submit','generation.reconcile')) then
    raise exception 'invalid outbox claim parameters' using errcode='22023';
  end if;

  return query
  with candidates as (
    select o.id
    from public.generation_outbox o
    where (p_event_type is null or o.event_type=p_event_type)
      and ((o.state='pending' and o.available_at<=now())
       or (p_allow_expired_reclaim and o.state='leased' and o.lease_expires_at<=now()))
    order by case when o.state='pending' then o.available_at else o.lease_expires_at end,o.created_at,o.id
    limit p_limit
    for update skip locked
  ), claimed as (
    update public.generation_outbox o
    set state='leased',
        attempt=o.attempt+1,
        fencing_token=o.fencing_token+1,
        lease_owner=p_worker_id,
        lease_expires_at=now()+make_interval(secs=>p_lease_seconds),
        updated_at=now()
    from candidates c
    where o.id=c.id
    returning o.id,o.job_id,o.event_type,o.event_key,o.lease_owner,
              o.fencing_token,o.attempt,o.lease_expires_at
  )
  select * from claimed;
end;
$$;

create or replace function public.ack_generation_outbox(
  p_outbox_id uuid,p_worker_id text,p_fencing_token bigint
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare v_state text;
begin
  if p_outbox_id is null or p_worker_id is null or p_fencing_token is null or p_fencing_token<1 then
    raise exception 'invalid outbox acknowledgement' using errcode='22023';
  end if;
  update public.generation_outbox
  set state='delivered',lease_owner=null,lease_expires_at=null,updated_at=now()
  where id=p_outbox_id and state='leased'
    and lease_owner=p_worker_id and fencing_token=p_fencing_token;
  if found then return 'delivered'; end if;
  select state into v_state from public.generation_outbox where id=p_outbox_id;
  if v_state='delivered' then return 'already_delivered'; end if;
  return 'stale_lease';
end;
$$;

create or replace function public.retry_generation_outbox(
  p_outbox_id uuid,p_worker_id text,p_fencing_token bigint,
  p_failure_class text,
  p_delay_seconds integer default 30,p_max_attempts integer default 5
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare
  v_attempt integer;
  v_job_id uuid;
  v_owner_id uuid;
  v_hold_id uuid;
  v_release_result text;
  v_release_reason text;
begin
  if p_outbox_id is null or p_worker_id is null or p_fencing_token is null or p_fencing_token<1
    or p_delay_seconds is null or p_delay_seconds<1 or p_delay_seconds>3600
    or p_max_attempts is null or p_max_attempts<1 or p_max_attempts>20
    or p_failure_class is null or p_failure_class not in ('pre_submit_transient','provider_confirmed_not_accepted') then
    raise exception 'invalid outbox retry parameters' using errcode='22023';
  end if;
  select attempt,job_id into v_attempt,v_job_id from public.generation_outbox
  where id=p_outbox_id and state='leased'
    and lease_owner=p_worker_id and fencing_token=p_fencing_token
  for update;
  if not found then return 'stale_lease'; end if;

  select owner_id into v_owner_id from public.customer_generation_jobs where id=v_job_id;
  if v_owner_id is null then raise exception 'generation job is missing'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_owner_id for update;
  perform 1 from public.customer_generation_jobs
    where id=v_job_id and state in ('queued','submitting') for update;
  if not found then raise exception 'job is not in a retryable pre-submit state'; end if;

  if v_attempt>=p_max_attempts then
    select id into v_hold_id from public.customer_wallet_holds
      where generation_job_id=v_job_id and state='held' and outcome_status='pending';
    if v_hold_id is null then raise exception 'retryable wallet hold is missing'; end if;
    v_release_reason:=case when p_failure_class='provider_confirmed_not_accepted'
      then 'provider_confirmed_failure' else 'preflight_failed' end;
    v_release_result:=public.release_customer_wallet_hold(v_hold_id,v_release_reason);
    if v_release_result not in ('released','already_released') then
      raise exception 'wallet hold could not be safely released';
    end if;
    update public.customer_generation_jobs set state='failed',updated_at=now()
      where id=v_job_id and state in ('queued','submitting');
  else
    update public.customer_generation_jobs set state='queued',updated_at=now()
      where id=v_job_id and state in ('queued','submitting');
  end if;

  update public.generation_outbox
  set state=case when v_attempt>=p_max_attempts then 'dead' else 'pending' end,
      available_at=case when v_attempt>=p_max_attempts then available_at
                        else now()+make_interval(secs=>p_delay_seconds) end,
      lease_owner=null,lease_expires_at=null,updated_at=now()
  where id=p_outbox_id;
  return case when v_attempt>=p_max_attempts then 'dead' else 'retry_scheduled' end;
end;
$$;

-- Use only when the provider outcome is ambiguous. This is terminal for the submit
-- event: it preserves the customer's hold and emits a separate reconciliation event.
create or replace function public.mark_generation_outbox_unknown(
  p_outbox_id uuid,p_worker_id text,p_fencing_token bigint,
  p_reconcile_outbox_id uuid,p_reconcile_event_key text
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare
  v_job_id uuid;
  v_owner_id uuid;
  v_hold_id uuid;
  v_event_type text;
begin
  if p_outbox_id is null or p_worker_id is null or p_fencing_token is null or p_fencing_token<1
    or p_reconcile_outbox_id is null or p_reconcile_event_key is null
    or length(p_reconcile_event_key) not between 16 and 160 then
    raise exception 'invalid unknown-outcome transition' using errcode='22023';
  end if;

  select job_id,event_type into v_job_id,v_event_type
  from public.generation_outbox
  where id=p_outbox_id and state='leased'
    and lease_owner=p_worker_id and fencing_token=p_fencing_token
  for update;
  if not found then return 'stale_lease'; end if;
  if v_event_type<>'generation.submit' then
    raise exception 'only submit events can enter unknown outcome' using errcode='22023';
  end if;

  select owner_id into v_owner_id from public.customer_generation_jobs
  where id=v_job_id for update;
  select id into v_hold_id from public.customer_wallet_holds
  where generation_job_id=v_job_id;
  if v_owner_id is null or v_hold_id is null then
    raise exception 'generation job bundle is incomplete';
  end if;

  perform 1 from public.customer_wallet_accounts where owner_id=v_owner_id for update;
  update public.customer_wallet_holds
  set outcome_status='unknown'
  where id=v_hold_id and state='held' and outcome_status in ('pending','unknown');
  if not found then
    raise exception 'customer credit hold is not safely held';
  end if;

  update public.customer_generation_jobs
  set state='reconciliation_required',updated_at=now()
  where id=v_job_id and state in ('queued','submitting','submitted','running','collecting','unknown_outcome');
  if not found then raise exception 'generation job cannot enter reconciliation'; end if;

  update public.generation_outbox
  set state='dead',lease_owner=null,lease_expires_at=null,updated_at=now()
  where id=p_outbox_id;

  insert into public.generation_outbox(
    id,job_id,event_type,event_key,state,available_at
  ) values (
    p_reconcile_outbox_id,v_job_id,'generation.reconcile',p_reconcile_event_key,'pending',now()
  );
  return 'reconciliation_queued';
end;
$$;


create or replace function public.mark_generation_job_submitting(
  p_job_id uuid,p_outbox_id uuid,p_worker_id text,p_fencing_token bigint
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare v_state text;
begin
  if p_job_id is null or p_outbox_id is null or p_worker_id is null
    or p_fencing_token is null or p_fencing_token<1 then
    raise exception 'invalid submitting transition' using errcode='22023';
  end if;
  perform 1 from public.generation_outbox
  where id=p_outbox_id and job_id=p_job_id and event_type='generation.submit'
    and state='leased' and lease_owner=p_worker_id and fencing_token=p_fencing_token
  for update;
  if not found then return 'stale_lease_or_invalid_state'; end if;

  update public.customer_generation_jobs
  set state='submitting',updated_at=now()
  where id=p_job_id and state='queued';
  if found then return 'submitting'; end if;
  select j.state into v_state
  from public.customer_generation_jobs j
  join public.generation_outbox o on o.job_id=j.id
  where j.id=p_job_id and o.id=p_outbox_id and o.event_type='generation.submit'
    and o.state='leased' and o.lease_owner=p_worker_id
    and o.fencing_token=p_fencing_token;
  if v_state='submitting' then return 'already_submitting'; end if;
  return 'stale_lease_or_invalid_state';
end;
$$;

create or replace function public.record_generation_job_submission(
  p_job_id uuid,p_outbox_id uuid,p_worker_id text,p_fencing_token bigint,
  p_provider_job_id text,p_provider_status text
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare v_existing_id text; v_existing_status text; v_state text;
begin
  if p_job_id is null or p_outbox_id is null or p_worker_id is null
    or p_fencing_token is null or p_fencing_token<1
    or p_provider_job_id is null or length(btrim(p_provider_job_id)) not between 1 and 256
    or p_provider_status is null or p_provider_status not in
      ('accepted','running','succeeded','failed','cancelled','unknown') then
    raise exception 'invalid provider submission record' using errcode='22023';
  end if;
  if p_provider_status='unknown' then
    raise exception 'unknown provider status must be reconciled, not recorded as accepted';
  end if;
  perform 1 from public.generation_outbox
  where id=p_outbox_id and job_id=p_job_id and event_type='generation.submit'
    and state='leased' and lease_owner=p_worker_id and fencing_token=p_fencing_token
  for update;
  if not found then return 'stale_lease_or_conflict'; end if;

  update public.customer_generation_jobs
  set provider_job_id=p_provider_job_id,provider_status=p_provider_status,
      state='submitted',updated_at=now()
  where id=p_job_id and state='submitting' and provider_job_id is null;
  if found then return 'recorded'; end if;

  select j.provider_job_id,j.provider_status,j.state
    into v_existing_id,v_existing_status,v_state
  from public.customer_generation_jobs j
  join public.generation_outbox o on o.job_id=j.id
  where j.id=p_job_id and o.id=p_outbox_id and o.event_type='generation.submit'
    and o.state='leased' and o.lease_owner=p_worker_id
    and o.fencing_token=p_fencing_token;
  if v_state='submitted' and v_existing_id=p_provider_job_id
    and v_existing_status=p_provider_status then
    return 'already_recorded';
  end if;
  return 'stale_lease_or_conflict';
end;
$$;

create or replace function public.fail_generation_before_submit(
  p_job_id uuid,p_outbox_id uuid,p_worker_id text,p_fencing_token bigint
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare
  v_owner_id uuid;
  v_hold_id uuid;
  v_release_result text;
  v_state text;
begin
  if p_job_id is null or p_outbox_id is null or p_worker_id is null
    or p_fencing_token is null or p_fencing_token<1 then
    raise exception 'invalid pre-submit failure transition' using errcode='22023';
  end if;
  perform 1 from public.generation_outbox
  where id=p_outbox_id and job_id=p_job_id and event_type='generation.submit'
    and state='leased' and lease_owner=p_worker_id and fencing_token=p_fencing_token
  for update;
  if not found then return 'stale_lease'; end if;

  select owner_id into v_owner_id from public.customer_generation_jobs where id=p_job_id;
  if v_owner_id is null then raise exception 'generation job is missing'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_owner_id for update;
  select state into v_state from public.customer_generation_jobs
    where id=p_job_id and state='queued' and provider_job_id is null for update;
  if not found then raise exception 'job is not in pre-submit state'; end if;
  select id into v_hold_id from public.customer_wallet_holds
    where generation_job_id=p_job_id and state='held' and outcome_status='pending';
  if v_hold_id is null then raise exception 'pre-submit wallet hold is missing'; end if;

  v_release_result:=public.release_customer_wallet_hold(v_hold_id,'preflight_failed');
  if v_release_result not in ('released','already_released') then
    raise exception 'pre-submit wallet hold could not be released';
  end if;
  update public.customer_generation_jobs set state='failed',updated_at=now()
    where id=p_job_id and state='queued';
  update public.generation_outbox
    set state='dead',lease_owner=null,lease_expires_at=null,updated_at=now()
    where id=p_outbox_id;
  return 'failed_no_charge';
end;
$$;

revoke all on function public.claim_generation_outbox(text,integer,integer,boolean,text) from public,anon,authenticated;
revoke all on function public.ack_generation_outbox(uuid,text,bigint) from public,anon,authenticated;
revoke all on function public.retry_generation_outbox(uuid,text,bigint,text,integer,integer) from public,anon,authenticated;
revoke all on function public.mark_generation_outbox_unknown(uuid,text,bigint,uuid,text) from public,anon,authenticated;
revoke all on function public.mark_generation_job_submitting(uuid,uuid,text,bigint) from public,anon,authenticated;
revoke all on function public.record_generation_job_submission(uuid,uuid,text,bigint,text,text) from public,anon,authenticated;
revoke all on function public.fail_generation_before_submit(uuid,uuid,text,bigint) from public,anon,authenticated;
grant execute on function public.claim_generation_outbox(text,integer,integer,boolean,text) to service_role;
grant execute on function public.ack_generation_outbox(uuid,text,bigint) to service_role;
grant execute on function public.retry_generation_outbox(uuid,text,bigint,text,integer,integer) to service_role;
grant execute on function public.mark_generation_outbox_unknown(uuid,text,bigint,uuid,text) to service_role;
grant execute on function public.mark_generation_job_submitting(uuid,uuid,text,bigint) to service_role;
grant execute on function public.record_generation_job_submission(uuid,uuid,text,bigint,text,text) to service_role;
grant execute on function public.fail_generation_before_submit(uuid,uuid,text,bigint) to service_role;
