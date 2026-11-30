-- PROPOSAL ONLY. Apply only after 0012_generation_jobs_and_outbox.sql
-- on a disposable PostgreSQL 17 database. Never apply to production as-is.
-- Adds a fenced, retryable lease protocol for OUTBOX DELIVERY only.
-- It does not claim/execute generation jobs or call external providers.

begin;

alter table public.outbox_events
  add column lease_token uuid,
  add column lease_expires_at timestamptz,
  add column dead_letter_at timestamptz,
  add column last_error_code text,
  add constraint outbox_events_lease_pair_check
    check ((lease_token is null) = (lease_expires_at is null)),
  add constraint outbox_events_delivery_terminal_check
    check (not (published_at is not null and dead_letter_at is not null)),
  add constraint outbox_events_error_code_check
    check (last_error_code is null or last_error_code ~ '^[a-zA-Z0-9_.-]{1,100}$');

create index outbox_events_reclaim_idx
  on public.outbox_events(lease_expires_at,id)
  where published_at is null and dead_letter_at is null and lease_token is not null;

create index outbox_events_ready_idx
  on public.outbox_events(available_at,id)
  where published_at is null and dead_letter_at is null and lease_token is null;

-- Claims a bounded batch. SKIP LOCKED lets multiple dispatchers compete
-- without waiting on rows already claimed by another transaction.
create function public.claim_generation_outbox_events(
  p_batch_size integer default 10,
  p_lease_seconds integer default 60
)
returns table(
  outbox_id bigint,
  event_id uuid,
  aggregate_id uuid,
  event_type text,
  payload jsonb,
  lease_token uuid,
  lease_expires_at timestamptz,
  delivery_attempts integer
)
language plpgsql
security definer
set search_path = ''
as $$
begin
  if p_batch_size is null or p_batch_size not between 1 and 100
     or p_lease_seconds is null or p_lease_seconds not between 10 and 3600 then
    raise exception 'Invalid outbox claim limits' using errcode='22023';
  end if;

  -- A worker that crashed on its final permitted attempt is dead-lettered
  -- only after its lease expires; no event is silently discarded mid-lease.
  update public.outbox_events e
     set dead_letter_at = pg_catalog.clock_timestamp(),
         lease_token = null,
         lease_expires_at = null,
         last_error_code = coalesce(e.last_error_code,'lease_expired_max_attempts')
   where e.published_at is null
     and e.dead_letter_at is null
     and e.delivery_attempts >= 8
     and (e.lease_token is null or e.lease_expires_at <= pg_catalog.clock_timestamp())
     and e.available_at <= pg_catalog.clock_timestamp();

  return query
  with candidates as (
    select e.id
      from public.outbox_events e
     where e.published_at is null
       and e.dead_letter_at is null
       and e.available_at <= pg_catalog.clock_timestamp()
       and e.delivery_attempts < 8
       and (e.lease_token is null or e.lease_expires_at <= pg_catalog.clock_timestamp())
     order by e.available_at,e.id
     limit p_batch_size
     for update skip locked
  ),
  claimed as (
    update public.outbox_events e
       set lease_token = pg_catalog.gen_random_uuid(),
           lease_expires_at = pg_catalog.clock_timestamp()
             + pg_catalog.make_interval(secs => p_lease_seconds),
           delivery_attempts = e.delivery_attempts + 1
      from candidates c
     where e.id=c.id
    returning e.id,e.event_id,e.aggregate_id,e.event_type,e.payload,
              e.lease_token,e.lease_expires_at,e.delivery_attempts
  )
  select c.id,c.event_id,c.aggregate_id,c.event_type,c.payload,
         c.lease_token,c.lease_expires_at,c.delivery_attempts
    from claimed c;
end;
$$;

-- Acknowledge only with the currently held, unexpired lease token.
create function public.ack_generation_outbox_event(
  p_outbox_id bigint,
  p_lease_token uuid
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_count integer;
begin
  update public.outbox_events e
     set published_at = pg_catalog.clock_timestamp(),
         lease_token = null,
         lease_expires_at = null,
         last_error_code = null
   where e.id=p_outbox_id
     and e.published_at is null
     and e.dead_letter_at is null
     and e.lease_token=p_lease_token
     and e.lease_expires_at > pg_catalog.clock_timestamp();

  get diagnostics v_count = row_count;
  return v_count=1;
end;
$$;

-- Retry is fenced by the current lease token. Backoff is supplied by the
-- trusted dispatcher, bounded here to 1 second .. 6 hours.
create function public.retry_generation_outbox_event(
  p_outbox_id bigint,
  p_lease_token uuid,
  p_error_code text,
  p_retry_after_seconds integer
)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_attempts integer;
  v_count integer;
  v_state text;
begin
  if p_error_code is null or p_error_code !~ '^[a-zA-Z0-9_.-]{1,100}$'
     or p_retry_after_seconds is null
     or p_retry_after_seconds not between 1 and 21600 then
    raise exception 'Invalid outbox retry parameters' using errcode='22023';
  end if;

  update public.outbox_events e
     set last_error_code=p_error_code,
         dead_letter_at=case when e.delivery_attempts >= 8
                             then pg_catalog.clock_timestamp() else null end,
         available_at=case when e.delivery_attempts >= 8
                           then e.available_at
                           else pg_catalog.clock_timestamp()
                             + pg_catalog.make_interval(secs => p_retry_after_seconds) end,
         lease_token=null,
         lease_expires_at=null
   where e.id=p_outbox_id
     and e.published_at is null
     and e.dead_letter_at is null
     and e.lease_token=p_lease_token
     and e.lease_expires_at > pg_catalog.clock_timestamp()
  returning e.delivery_attempts,e.dead_letter_at into v_attempts,v_state;

  get diagnostics v_count = row_count;
  if v_count=0 then
    return 'stale_lease';
  end if;
  if v_state is not null then
    return 'dead_letter';
  end if;
  return 'retry_scheduled';
end;
$$;

revoke all on function public.claim_generation_outbox_events(integer,integer)
  from public,anon,authenticated;
revoke all on function public.ack_generation_outbox_event(bigint,uuid)
  from public,anon,authenticated;
revoke all on function public.retry_generation_outbox_event(bigint,uuid,text,integer)
  from public,anon,authenticated;

grant execute on function public.claim_generation_outbox_events(integer,integer)
  to service_role;
grant execute on function public.ack_generation_outbox_event(bigint,uuid)
  to service_role;
grant execute on function public.retry_generation_outbox_event(bigint,uuid,text,integer)
  to service_role;

comment on function public.claim_generation_outbox_events(integer,integer) is
  'Service-role-only bounded outbox claim with SKIP LOCKED and expiring fencing token; dispatch only, no generation execution.';
comment on function public.ack_generation_outbox_event(bigint,uuid) is
  'Acknowledges durable downstream handoff only when the current outbox lease token is unexpired.';
comment on function public.retry_generation_outbox_event(bigint,uuid,text,integer) is
  'Schedules bounded outbox retry or dead-letters after eight delivery attempts; stale lease tokens cannot mutate state.';

commit;
