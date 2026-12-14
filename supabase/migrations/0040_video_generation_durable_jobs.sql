-- Durable, owner-scoped video preparation records and a fenced worker queue.
-- This migration does not enable a provider, admit a paid job, or reserve credits.
-- Apply only after reviewing the complete production migration chain.

create table if not exists public.video_generation_jobs (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  idempotency_key uuid not null,
  status text not null default 'prepared'
    check (status in ('prepared','queued','processing','succeeded','failed','uncertain','cancelled')),
  request_snapshot jsonb not null
    check (jsonb_typeof(request_snapshot) = 'object'),
  worker_attempts integer not null default 0 check (worker_attempts >= 0),
  max_attempts integer not null default 3 check (max_attempts between 1 and 10),
  available_at timestamptz not null default now(),
  lease_owner text,
  lease_token uuid,
  lease_expires_at timestamptz,
  provider text,
  provider_job_id text,
  error_code text,
  error_message text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz,
  unique(owner_id, idempotency_key),
  constraint video_generation_job_lease_consistency check (
    (status = 'processing' and lease_owner is not null and lease_token is not null
      and lease_expires_at is not null)
    or
    (status <> 'processing' and lease_owner is null and lease_token is null
      and lease_expires_at is null)
  )
);

create index if not exists video_generation_jobs_owner_created_idx
  on public.video_generation_jobs(owner_id, created_at desc);
create index if not exists video_generation_jobs_queue_idx
  on public.video_generation_jobs(available_at, created_at)
  where status = 'queued' and worker_attempts < max_attempts;

alter table public.video_generation_jobs enable row level security;
revoke all on public.video_generation_jobs from public, anon, authenticated;
grant select on public.video_generation_jobs to authenticated;
grant select, insert, update, delete on public.video_generation_jobs to service_role;
drop policy if exists video_generation_jobs_owner_read on public.video_generation_jobs;
create policy video_generation_jobs_owner_read on public.video_generation_jobs
  for select to authenticated using (auth.uid() = owner_id);

create table if not exists public.video_generation_job_events (
  id bigint generated always as identity primary key,
  job_id uuid not null references public.video_generation_jobs(id) on delete cascade,
  owner_id uuid not null references auth.users(id) on delete cascade,
  event_type text not null check (char_length(event_type) between 1 and 80),
  from_status text,
  to_status text not null,
  event_data jsonb not null default '{}'::jsonb
    check (jsonb_typeof(event_data) = 'object'),
  created_at timestamptz not null default now()
);
create index if not exists video_generation_job_events_job_created_idx
  on public.video_generation_job_events(job_id, created_at, id);

alter table public.video_generation_job_events enable row level security;
revoke all on public.video_generation_job_events from public, anon, authenticated;
grant select, insert on public.video_generation_job_events to service_role;
grant select on public.video_generation_job_events to authenticated;
drop policy if exists video_generation_job_events_owner_read on public.video_generation_job_events;
create policy video_generation_job_events_owner_read on public.video_generation_job_events
  for select to authenticated using (
    auth.uid() = owner_id
    and exists (
      select 1 from public.video_generation_jobs j
       where j.id = video_generation_job_events.job_id
         and j.owner_id = auth.uid()
    )
  );

create or replace function public.prevent_video_generation_event_mutation()
returns trigger language plpgsql set search_path='' as $$
begin
  -- Permit referential cascades for account/job deletion, but reject direct
  -- client or service writes that rewrite or erase the audit trail.
  if tg_op = 'DELETE' and pg_catalog.pg_trigger_depth() > 1 then
    return old;
  end if;
  raise exception 'video_generation_job_events_are_append_only';
end;
$$;
drop trigger if exists video_generation_job_events_immutable on public.video_generation_job_events;
create trigger video_generation_job_events_immutable
  before update or delete on public.video_generation_job_events
  for each row execute function public.prevent_video_generation_event_mutation();

create or replace function public.create_video_generation_job(
  p_owner_id uuid,
  p_idempotency_key uuid,
  p_request_snapshot jsonb
) returns table(outcome text, job_id uuid)
language plpgsql security definer set search_path='' as $$
declare
  v_job public.video_generation_jobs%rowtype;
begin
  if p_owner_id is null or p_idempotency_key is null
     or p_request_snapshot is null
     or jsonb_typeof(p_request_snapshot) <> 'object'
     or pg_catalog.octet_length(p_request_snapshot::text) > 65536 then
    raise exception 'invalid_video_generation_job_request';
  end if;

  insert into public.video_generation_jobs(owner_id,idempotency_key,request_snapshot)
  values (p_owner_id,p_idempotency_key,p_request_snapshot)
  on conflict (owner_id,idempotency_key) do nothing
  returning * into v_job;

  if found then
    insert into public.video_generation_job_events(
      job_id,owner_id,event_type,from_status,to_status,event_data
    ) values (
      v_job.id,p_owner_id,'job.prepared',null,'prepared','{}'::jsonb
    );
    return query select 'created'::text,v_job.id;
    return;
  end if;

  select * into v_job from public.video_generation_jobs
   where owner_id=p_owner_id and idempotency_key=p_idempotency_key
   for update;
  if v_job.request_snapshot <> p_request_snapshot then
    raise exception 'video_generation_idempotency_conflict';
  end if;
  return query select 'already_created'::text,v_job.id;
end;
$$;

-- Workers may claim only jobs that a future, separately gated admission path
-- explicitly changes from prepared to queued. No route in this release queues jobs.
create or replace function public.claim_video_generation_jobs(
  p_worker_id text,
  p_limit integer default 1,
  p_lease_seconds integer default 60
) returns table(job_id uuid, lease_token uuid, request_snapshot jsonb, worker_attempts integer)
language plpgsql security definer set search_path='' as $$
declare
  v_job public.video_generation_jobs%rowtype;
  v_token uuid;
begin
  if p_worker_id is null or pg_catalog.length(pg_catalog.btrim(p_worker_id)) not between 1 and 100
     or p_limit is null or p_limit not between 1 and 10
     or p_lease_seconds is null or p_lease_seconds not between 15 and 600 then
    raise exception 'invalid_video_generation_worker_claim';
  end if;

  for v_job in
    select j.* from public.video_generation_jobs as j
     where j.status='queued' and j.available_at <= pg_catalog.now()
       and j.worker_attempts < j.max_attempts
     order by j.available_at, j.created_at
     limit p_limit
     for update skip locked
  loop
    v_token := pg_catalog.gen_random_uuid();
    update public.video_generation_jobs as jobs
       set status='processing', worker_attempts=jobs.worker_attempts+1,
           lease_owner=p_worker_id, lease_token=v_token,
           lease_expires_at=pg_catalog.now() + pg_catalog.make_interval(secs => p_lease_seconds),
           updated_at=pg_catalog.now()
     where id=v_job.id
     returning * into v_job;

    insert into public.video_generation_job_events(
      job_id,owner_id,event_type,from_status,to_status,event_data
    ) values (
      v_job.id,v_job.owner_id,'job.claimed','queued','processing',
      pg_catalog.jsonb_build_object('worker_attempt',v_job.worker_attempts)
    );
    job_id := v_job.id;
    lease_token := v_token;
    request_snapshot := v_job.request_snapshot;
    worker_attempts := v_job.worker_attempts;
    return next;
  end loop;
end;
$$;

create or replace function public.finish_video_generation_job(
  p_job_id uuid,
  p_worker_id text,
  p_lease_token uuid,
  p_outcome text,
  p_error_code text default null,
  p_error_message text default null
) returns text
language plpgsql security definer set search_path='' as $$
declare
  v_job public.video_generation_jobs%rowtype;
begin
  if p_job_id is null or p_worker_id is null or p_lease_token is null
     or p_outcome is null or p_outcome not in ('succeeded','failed','uncertain') then
    raise exception 'invalid_video_generation_job_finish';
  end if;

  select * into v_job from public.video_generation_jobs
   where id=p_job_id for update;
  if not found then raise exception 'video_generation_job_not_found'; end if;
  if v_job.status <> 'processing' or v_job.lease_owner <> p_worker_id
     or v_job.lease_token <> p_lease_token
     or v_job.lease_expires_at <= pg_catalog.now() then
    raise exception 'stale_video_generation_job_lease';
  end if;

  update public.video_generation_jobs
     set status=p_outcome, lease_owner=null, lease_token=null, lease_expires_at=null,
         error_code=left(p_error_code,100), error_message=left(p_error_message,500),
         updated_at=pg_catalog.now(),
         completed_at=case when p_outcome in ('succeeded','failed') then pg_catalog.now() else null end
   where id=p_job_id;

  insert into public.video_generation_job_events(
    job_id,owner_id,event_type,from_status,to_status,event_data
  ) values (
    p_job_id,v_job.owner_id,'job.'||p_outcome,'processing',p_outcome,
    pg_catalog.jsonb_build_object('error_code',left(p_error_code,100))
  );
  return 'recorded';
end;
$$;

create or replace function public.requeue_expired_video_generation_jobs(
  p_limit integer default 50
) returns integer
language plpgsql security definer set search_path='' as $video_recovery$
declare
  v_job public.video_generation_jobs%rowtype;
  v_count integer := 0;
  v_target text;
begin
  if p_limit is null or p_limit not between 1 and 200 then
    raise exception 'invalid_video_generation_recovery_limit';
  end if;

  for v_job in
    select * from public.video_generation_jobs
     where status='processing' and lease_expires_at <= pg_catalog.now()
     order by lease_expires_at, created_at
     limit p_limit
     for update skip locked
  loop
    v_target := case when v_job.worker_attempts < v_job.max_attempts then 'queued' else 'uncertain' end;
    update public.video_generation_jobs
       set status=v_target, lease_owner=null, lease_token=null, lease_expires_at=null,
           available_at=case when v_target='queued' then pg_catalog.now() else available_at end,
           error_code=case when v_target='uncertain' then 'worker_lease_exhausted' else error_code end,
           updated_at=pg_catalog.now()
     where id=v_job.id;

    insert into public.video_generation_job_events(
      job_id,owner_id,event_type,from_status,to_status,event_data
    ) values (
      v_job.id,v_job.owner_id,'job.lease_expired','processing',v_target,
      pg_catalog.jsonb_build_object('worker_attempt',v_job.worker_attempts)
    );
    v_count := v_count + 1;
  end loop;
  return v_count;
end;
$video_recovery$;
revoke all on function public.prevent_video_generation_event_mutation() from public,anon,authenticated;
revoke all on function public.create_video_generation_job(uuid,uuid,jsonb) from public,anon,authenticated;
revoke all on function public.claim_video_generation_jobs(text,integer,integer) from public,anon,authenticated;
revoke all on function public.finish_video_generation_job(uuid,text,uuid,text,text,text) from public,anon,authenticated;
revoke all on function public.requeue_expired_video_generation_jobs(integer) from public,anon,authenticated;
grant execute on function public.create_video_generation_job(uuid,uuid,jsonb) to service_role;
grant execute on function public.claim_video_generation_jobs(text,integer,integer) to service_role;
grant execute on function public.finish_video_generation_job(uuid,text,uuid,text,text,text) to service_role;
grant execute on function public.requeue_expired_video_generation_jobs(integer) to service_role;
