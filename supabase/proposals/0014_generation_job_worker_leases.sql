-- PROPOSAL ONLY. Apply after 0012 and 0013 on disposable PostgreSQL 17.
-- This is a generation-job EXECUTION lease protocol, distinct from outbox delivery.
-- No provider calls, billing, Storage writes, or production execution are enabled.

begin;

alter table public.generation_jobs
  drop constraint generation_jobs_status_check,
  add constraint generation_jobs_status_check
    check (status in ('queued','running','retry_wait','succeeded','failed','cancelled')),
  add column attempt_count integer not null default 0
    check (attempt_count >= 0),
  add column max_attempts integer not null default 8
    check (max_attempts between 1 and 8),
  add column worker_id text,
  add column lease_token uuid,
  add column lease_expires_at timestamptz,
  add column heartbeat_at timestamptz,
  add column next_attempt_at timestamptz,
  add column last_error_code text,
  add constraint generation_jobs_lease_pair_check
    check ((lease_token is null) = (lease_expires_at is null)),
  add constraint generation_jobs_running_lease_check
    check ((status = 'running') = (lease_token is not null)),
  add constraint generation_jobs_worker_pair_check
    check ((worker_id is null) = (lease_token is null)),
  add constraint generation_jobs_error_code_check
    check (last_error_code is null or last_error_code ~ '^[a-zA-Z0-9_.-]{1,100}$');

create index generation_jobs_claim_idx
  on public.generation_jobs(next_attempt_at,created_at,id)
  where status in ('queued','retry_wait');
create index generation_jobs_expired_lease_idx
  on public.generation_jobs(lease_expires_at,id)
  where status='running';

-- Atomically recover expired jobs and claim a bounded batch.
create function public.claim_generation_jobs(
  p_worker_id text,
  p_batch_size integer default 1,
  p_lease_seconds integer default 120
)
returns table(
  job_id uuid,user_id uuid,project_id uuid,job_type text,
  provider text,model text,request_snapshot jsonb,
  attempt_count integer,max_attempts integer,
  lease_token uuid,lease_expires_at timestamptz
)
language plpgsql
security definer
set search_path = ''
as $$
begin
  if p_worker_id is null or char_length(btrim(p_worker_id)) not between 1 and 100
     or p_batch_size is null or p_batch_size not between 1 and 20
     or p_lease_seconds is null or p_lease_seconds not between 30 and 1800 then
    raise exception 'Invalid generation worker claim limits' using errcode='22023';
  end if;

  -- Expired running jobs are either made claimable again or failed closed
  -- once their configured attempt budget is exhausted.
  update public.generation_jobs j
     set status = case when j.attempt_count >= j.max_attempts then 'failed' else 'retry_wait' end,
         completed_at = case when j.attempt_count >= j.max_attempts
                             then pg_catalog.clock_timestamp() else null end,
         next_attempt_at = case when j.attempt_count >= j.max_attempts
                                then null else pg_catalog.clock_timestamp() end,
         worker_id = null, lease_token = null, lease_expires_at = null,
         heartbeat_at = null,
         last_error_code = coalesce(j.last_error_code,'worker_lease_expired'),
         updated_at = pg_catalog.clock_timestamp()
   where j.status='running'
     and j.lease_expires_at <= pg_catalog.clock_timestamp();

  return query
  with candidates as (
    select j.id
      from public.generation_jobs j
     where j.status in ('queued','retry_wait')
       and (j.next_attempt_at is null or j.next_attempt_at <= pg_catalog.clock_timestamp())
       and j.attempt_count < j.max_attempts
     order by coalesce(j.next_attempt_at,j.created_at),j.created_at,j.id
     limit p_batch_size
     for update skip locked
  ), claimed as (
    update public.generation_jobs j
       set status='running',
           attempt_count=j.attempt_count+1,
           worker_id=btrim(p_worker_id),
           lease_token=pg_catalog.gen_random_uuid(),
           lease_expires_at=pg_catalog.clock_timestamp()
             + pg_catalog.make_interval(secs => p_lease_seconds),
           heartbeat_at=pg_catalog.clock_timestamp(),
           next_attempt_at=null,
           completed_at=null,
           updated_at=pg_catalog.clock_timestamp()
      from candidates c
     where j.id=c.id
    returning j.id,j.user_id,j.project_id,j.job_type,j.provider,j.model,
              j.request_snapshot,j.attempt_count,j.max_attempts,
              j.lease_token,j.lease_expires_at
  )
  select c.id,c.user_id,c.project_id,c.job_type,c.provider,c.model,
         c.request_snapshot,c.attempt_count,c.max_attempts,
         c.lease_token,c.lease_expires_at
    from claimed c;
end;
$$;

create function public.heartbeat_generation_job(
  p_job_id uuid,p_lease_token uuid,p_lease_seconds integer default 120
)
returns timestamptz
language plpgsql
security definer
set search_path = ''
as $$
declare v_expiry timestamptz;
begin
  if p_lease_seconds is null or p_lease_seconds not between 30 and 1800 then
    raise exception 'Invalid generation heartbeat lease' using errcode='22023';
  end if;
  update public.generation_jobs j
     set heartbeat_at=pg_catalog.clock_timestamp(),
         lease_expires_at=pg_catalog.clock_timestamp()
           + pg_catalog.make_interval(secs => p_lease_seconds),
         updated_at=pg_catalog.clock_timestamp()
   where j.id=p_job_id and j.status='running'
     and j.lease_token=p_lease_token
     and j.lease_expires_at > pg_catalog.clock_timestamp()
  returning j.lease_expires_at into v_expiry;
  return v_expiry;
end;
$$;

create function public.complete_generation_job(
  p_job_id uuid,p_lease_token uuid
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare v_count integer;
begin
  update public.generation_jobs j
     set status='succeeded',completed_at=pg_catalog.clock_timestamp(),
         worker_id=null,lease_token=null,lease_expires_at=null,
         heartbeat_at=null,next_attempt_at=null,last_error_code=null,
         updated_at=pg_catalog.clock_timestamp()
   where j.id=p_job_id and j.status='running'
     and j.lease_token=p_lease_token
     and j.lease_expires_at > pg_catalog.clock_timestamp();
  get diagnostics v_count=row_count;
  return v_count=1;
end;
$$;

create function public.fail_generation_job(
  p_job_id uuid,p_lease_token uuid,p_error_code text,
  p_retryable boolean default true,p_retry_after_seconds integer default 60
)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare v_count integer; v_status text;
begin
  if p_error_code is null or p_error_code !~ '^[a-zA-Z0-9_.-]{1,100}$'
     or p_retry_after_seconds is null
     or p_retry_after_seconds not between 1 and 21600 then
    raise exception 'Invalid generation failure parameters' using errcode='22023';
  end if;

  update public.generation_jobs j
     set status=case when p_retryable and j.attempt_count < j.max_attempts
                     then 'retry_wait' else 'failed' end,
         completed_at=case when p_retryable and j.attempt_count < j.max_attempts
                           then null else pg_catalog.clock_timestamp() end,
         next_attempt_at=case when p_retryable and j.attempt_count < j.max_attempts
                              then pg_catalog.clock_timestamp()
                                + pg_catalog.make_interval(secs => p_retry_after_seconds)
                              else null end,
         last_error_code=p_error_code,
         worker_id=null,lease_token=null,lease_expires_at=null,heartbeat_at=null,
         updated_at=pg_catalog.clock_timestamp()
   where j.id=p_job_id and j.status='running'
     and j.lease_token=p_lease_token
     and j.lease_expires_at > pg_catalog.clock_timestamp()
  returning j.status into v_status;

  get diagnostics v_count=row_count;
  if v_count=0 then return 'stale_lease'; end if;
  return v_status;
end;
$$;

revoke all on function public.claim_generation_jobs(text,integer,integer)
  from public,anon,authenticated;
revoke all on function public.heartbeat_generation_job(uuid,uuid,integer)
  from public,anon,authenticated;
revoke all on function public.complete_generation_job(uuid,uuid)
  from public,anon,authenticated;
revoke all on function public.fail_generation_job(uuid,uuid,text,boolean,integer)
  from public,anon,authenticated;

grant execute on function public.claim_generation_jobs(text,integer,integer) to service_role;
grant execute on function public.heartbeat_generation_job(uuid,uuid,integer) to service_role;
grant execute on function public.complete_generation_job(uuid,uuid) to service_role;
grant execute on function public.fail_generation_job(uuid,uuid,text,boolean,integer) to service_role;

comment on function public.claim_generation_jobs(text,integer,integer) is
  'Service-role-only bounded job claim with lease token, attempt counter, and expired-lease recovery. Does not call providers.';
comment on function public.heartbeat_generation_job(uuid,uuid,integer) is
  'Extends only the current unexpired generation-job lease; stale tokens return NULL.';
comment on function public.complete_generation_job(uuid,uuid) is
  'Marks a job successful only with its current unexpired worker lease token.';
comment on function public.fail_generation_job(uuid,uuid,text,boolean,integer) is
  'Fenced retry/failure transition with bounded backoff and max-attempt enforcement.';

commit;
