-- PROPOSED ONLY. Apply only to a disposable PostgreSQL 17 fixture.
-- Adds durable, lease-fenced provider observations for generation.reconcile events.
-- This layer records status only. It never captures/releases customer credits.

create table if not exists public.generation_provider_observations (
  id uuid primary key default gen_random_uuid(),
  outbox_id uuid not null references public.generation_outbox(id) on delete restrict,
  fencing_token bigint not null check (fencing_token > 0),
  job_id uuid not null references public.customer_generation_jobs(id) on delete restrict,
  provider_job_id text not null check (length(btrim(provider_job_id)) between 1 and 256),
  provider_status text not null check (provider_status in (
    'accepted','running','succeeded','failed','cancelled','unknown'
  )),
  observed_at timestamptz not null default now(),
  unique(outbox_id, fencing_token)
);

alter table public.generation_provider_observations enable row level security;
revoke all on table public.generation_provider_observations from public, anon, authenticated, service_role;

create or replace function public.record_generation_reconciliation_observation(
  p_outbox_id uuid,
  p_job_id uuid,
  p_worker_id text,
  p_fencing_token bigint,
  p_provider_job_id text,
  p_provider_status text
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare
  v_saved_provider_job_id text;
  v_event_type text;
  v_state text;
  v_existing public.generation_provider_observations%rowtype;
begin
  if p_outbox_id is null or p_job_id is null
    or p_worker_id is null or length(btrim(p_worker_id)) not between 1 and 128
    or p_fencing_token is null or p_fencing_token < 1
    or p_provider_job_id is null or length(btrim(p_provider_job_id)) not between 1 and 256
    or p_provider_status is null or p_provider_status not in
      ('accepted','running','succeeded','failed','cancelled','unknown') then
    raise exception 'invalid reconciliation observation' using errcode='22023';
  end if;

  select event_type into v_event_type
  from public.generation_outbox
  where id=p_outbox_id and job_id=p_job_id
    and state='leased' and lease_owner=p_worker_id
    and fencing_token=p_fencing_token
  for update;
  if not found or v_event_type <> 'generation.reconcile' then
    return 'stale_lease_or_invalid_event';
  end if;

  select provider_job_id,state into v_saved_provider_job_id,v_state
  from public.customer_generation_jobs
  where id=p_job_id
  for update;
  if not found or v_saved_provider_job_id is null
    or v_saved_provider_job_id <> p_provider_job_id
    or v_state not in ('reconciliation_required','submitted','running','collecting') then
    return 'job_identity_or_state_conflict';
  end if;

  select * into v_existing
  from public.generation_provider_observations
  where outbox_id=p_outbox_id and fencing_token=p_fencing_token;
  if found then
    if v_existing.job_id=p_job_id
      and v_existing.provider_job_id=p_provider_job_id
      and v_existing.provider_status=p_provider_status then
      return 'already_recorded';
    end if;
    return 'observation_conflict';
  end if;

  insert into public.generation_provider_observations(
    outbox_id,fencing_token,job_id,provider_job_id,provider_status
  ) values (p_outbox_id,p_fencing_token,p_job_id,p_provider_job_id,p_provider_status);

  update public.customer_generation_jobs
  set provider_status=p_provider_status,updated_at=now()
  where id=p_job_id;

  return 'recorded';
end;
$$;

create or replace function public.retry_generation_reconciliation(
  p_outbox_id uuid,
  p_job_id uuid,
  p_worker_id text,
  p_fencing_token bigint,
  p_delay_seconds integer default 60,
  p_reason_code text default 'provider_status_pending'
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare
  v_event_type text;
  v_job_state text;
  v_provider_status text;
begin
  if p_outbox_id is null or p_job_id is null
    or p_worker_id is null or length(btrim(p_worker_id)) not between 1 and 128
    or p_fencing_token is null or p_fencing_token < 1
    or p_delay_seconds is null or p_delay_seconds < 1 or p_delay_seconds > 3600
    or p_reason_code is null or p_reason_code not in (
      'provider_job_still_running','provider_status_unknown'
    ) then
    raise exception 'invalid reconciliation retry' using errcode='22023';
  end if;

  select event_type into v_event_type
  from public.generation_outbox
  where id=p_outbox_id and job_id=p_job_id
    and state='leased' and lease_owner=p_worker_id
    and fencing_token=p_fencing_token
  for update;
  if not found or v_event_type <> 'generation.reconcile' then
    return 'stale_lease_or_invalid_event';
  end if;

  select state,provider_status into v_job_state,v_provider_status
  from public.customer_generation_jobs
  where id=p_job_id
  for update;
  if not found or v_job_state not in ('reconciliation_required','submitted','running','collecting')
    or v_provider_status not in ('accepted','running','unknown') then
    return 'job_not_retryable';
  end if;

  update public.generation_outbox
  set state='pending',
      available_at=now()+make_interval(secs=>p_delay_seconds),
      lease_owner=null,lease_expires_at=null,updated_at=now()
  where id=p_outbox_id;
  return 'retry_scheduled';
end;
$$;

revoke all on function public.record_generation_reconciliation_observation(uuid,uuid,text,bigint,text,text) from public,anon,authenticated;
revoke all on function public.retry_generation_reconciliation(uuid,uuid,text,bigint,integer,text) from public,anon,authenticated;
grant execute on function public.record_generation_reconciliation_observation(uuid,uuid,text,bigint,text,text) to service_role;
grant execute on function public.retry_generation_reconciliation(uuid,uuid,text,bigint,integer,text) to service_role;
