-- PROPOSAL ONLY. Apply after 0012–0016 on disposable PostgreSQL 17.
-- Fenced claim/retry protocol for the exact-object generated media cleanup queue.
begin;

alter table public.generation_media_cleanup_jobs
  add column worker_id text,
  add column lease_token uuid,
  add column lease_expires_at timestamptz,
  add constraint generation_media_cleanup_lease_pair_check
    check ((lease_token is null) = (lease_expires_at is null)),
  add constraint generation_media_cleanup_processing_lease_check
    check ((status='processing') = (lease_token is not null)),
  add constraint generation_media_cleanup_worker_pair_check
    check ((worker_id is null) = (lease_token is null));

create index generation_media_cleanup_expired_lease_idx
  on public.generation_media_cleanup_jobs(lease_expires_at,id)
  where status='processing';

create function public.claim_generation_media_cleanup_jobs(
  p_worker_id text,
  p_batch_size integer default 10,
  p_lease_seconds integer default 120
)
returns table(
  cleanup_job_id uuid,owner_id uuid,object_path text,reason_code text,
  attempt_count integer,lease_token uuid,lease_expires_at timestamptz
)
language plpgsql
security definer
set search_path=pg_catalog,public
as $$
begin
  if p_worker_id is null or char_length(btrim(p_worker_id)) not between 1 and 100
     or p_batch_size is null or p_batch_size not between 1 and 20
     or p_lease_seconds is null or p_lease_seconds not between 30 and 1800 then
    raise exception 'Invalid generated media cleanup claim limits' using errcode='22023';
  end if;

  -- A queued orphan may have become referenced before this claim cycle.
  -- Mark it complete without touching Storage; the worker also checks again
  -- immediately before issuing the exact-object delete.
  update public.generation_media_cleanup_jobs q
     set status='completed',
         completed_at=pg_catalog.clock_timestamp(),
         worker_id=null,lease_token=null,lease_expires_at=null,
         last_error_code=null,updated_at=pg_catalog.clock_timestamp()
   where q.status in ('pending','retry')
     and exists (
       select 1 from public.media_assets m
       where m.owner_id=q.owner_id and m.storage_path=q.object_path
     );

  update public.generation_media_cleanup_jobs q
     set status=case when q.attempt_count>=8 then 'dead_letter' else 'retry' end,
         next_attempt_at=case when q.attempt_count>=8 then q.next_attempt_at
                              else pg_catalog.clock_timestamp() end,
         worker_id=null,lease_token=null,lease_expires_at=null,
         updated_at=pg_catalog.clock_timestamp(),
         last_error_code=coalesce(q.last_error_code,'cleanup_lease_expired')
   where q.status='processing'
     and q.lease_expires_at<=pg_catalog.clock_timestamp();

  return query
  with candidates as (
    select q.id
      from public.generation_media_cleanup_jobs q
     where q.status in ('pending','retry')
       and q.attempt_count<8
       and q.next_attempt_at<=pg_catalog.clock_timestamp()
     order by q.next_attempt_at,q.created_at,q.id
     limit p_batch_size
     for update skip locked
  ), claimed as (
    update public.generation_media_cleanup_jobs q
       set status='processing',
           attempt_count=q.attempt_count+1,
           worker_id=btrim(p_worker_id),
           lease_token=pg_catalog.gen_random_uuid(),
           lease_expires_at=pg_catalog.clock_timestamp()
             + pg_catalog.make_interval(secs=>p_lease_seconds),
           updated_at=pg_catalog.clock_timestamp()
      from candidates c
     where q.id=c.id
    returning q.id,q.owner_id,q.object_path,q.reason_code,
              q.attempt_count,q.lease_token,q.lease_expires_at
  )
  select c.id,c.owner_id,c.object_path,c.reason_code,
         c.attempt_count,c.lease_token,c.lease_expires_at
    from claimed c;
end;
$$;

create function public.heartbeat_generation_media_cleanup(
  p_cleanup_job_id uuid,p_lease_token uuid,p_lease_seconds integer default 120
)
returns timestamptz
language plpgsql
security definer
set search_path=pg_catalog,public
as $$
declare v_expiry timestamptz;
begin
  if p_lease_seconds is null or p_lease_seconds not between 30 and 1800 then
    raise exception 'Invalid cleanup heartbeat lease' using errcode='22023';
  end if;
  update public.generation_media_cleanup_jobs q
     set lease_expires_at=pg_catalog.clock_timestamp()
           + pg_catalog.make_interval(secs=>p_lease_seconds),
         updated_at=pg_catalog.clock_timestamp()
   where q.id=p_cleanup_job_id and q.status='processing'
     and q.lease_token=p_lease_token
     and q.lease_expires_at>pg_catalog.clock_timestamp()
  returning q.lease_expires_at into v_expiry;
  return v_expiry;
end;
$$;

create function public.complete_generation_media_cleanup(
  p_cleanup_job_id uuid,p_lease_token uuid
)
returns boolean
language plpgsql
security definer
set search_path=pg_catalog,public
as $$
declare v_count integer;
begin
  update public.generation_media_cleanup_jobs q
     set status='completed',completed_at=pg_catalog.clock_timestamp(),
         worker_id=null,lease_token=null,lease_expires_at=null,
         last_error_code=null,updated_at=pg_catalog.clock_timestamp()
   where q.id=p_cleanup_job_id and q.status='processing'
     and q.lease_token=p_lease_token
     and q.lease_expires_at>pg_catalog.clock_timestamp();
  get diagnostics v_count=row_count;
  return v_count=1;
end;
$$;

create function public.fail_generation_media_cleanup(
  p_cleanup_job_id uuid,p_lease_token uuid,p_error_code text,
  p_retryable boolean default true,p_retry_after_seconds integer default 60
)
returns text
language plpgsql
security definer
set search_path=pg_catalog,public
as $$
declare v_status text; v_count integer;
begin
  if p_error_code is null or p_error_code !~ '^[a-zA-Z0-9_.-]{1,100}$'
     or p_retry_after_seconds is null
     or p_retry_after_seconds not between 1 and 21600 then
    raise exception 'Invalid cleanup failure parameters' using errcode='22023';
  end if;

  update public.generation_media_cleanup_jobs q
     set status=case when p_retryable and q.attempt_count<8 then 'retry' else 'dead_letter' end,
         next_attempt_at=case when p_retryable and q.attempt_count<8
                              then pg_catalog.clock_timestamp()
                                + pg_catalog.make_interval(secs=>p_retry_after_seconds)
                              else q.next_attempt_at end,
         worker_id=null,lease_token=null,lease_expires_at=null,
         last_error_code=p_error_code,updated_at=pg_catalog.clock_timestamp()
   where q.id=p_cleanup_job_id and q.status='processing'
     and q.lease_token=p_lease_token
     and q.lease_expires_at>pg_catalog.clock_timestamp()
  returning q.status into v_status;

  get diagnostics v_count=row_count;
  if v_count=0 then return 'stale_lease'; end if;
  return v_status;
end;
$$;

revoke all on function public.claim_generation_media_cleanup_jobs(text,integer,integer)
  from public,anon,authenticated;
revoke all on function public.heartbeat_generation_media_cleanup(uuid,uuid,integer)
  from public,anon,authenticated;
revoke all on function public.complete_generation_media_cleanup(uuid,uuid)
  from public,anon,authenticated;
revoke all on function public.fail_generation_media_cleanup(uuid,uuid,text,boolean,integer)
  from public,anon,authenticated;

grant execute on function public.claim_generation_media_cleanup_jobs(text,integer,integer) to service_role;
grant execute on function public.heartbeat_generation_media_cleanup(uuid,uuid,integer) to service_role;
grant execute on function public.complete_generation_media_cleanup(uuid,uuid) to service_role;
grant execute on function public.fail_generation_media_cleanup(uuid,uuid,text,boolean,integer) to service_role;

comment on function public.claim_generation_media_cleanup_jobs(text,integer,integer) is
  'Service-role-only bounded exact-object cleanup claim with lease fencing and expired-lease recovery.';
comment on function public.complete_generation_media_cleanup(uuid,uuid) is
  'Completes one cleanup job only with its current unexpired lease token.';
comment on function public.fail_generation_media_cleanup(uuid,uuid,text,boolean,integer) is
  'Fenced retry/dead-letter transition for generated media orphan cleanup.';

commit;
