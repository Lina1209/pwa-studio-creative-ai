-- PROPOSAL ONLY — NOT AN APPLY-READY PRODUCTION MIGRATION.
-- Location under supabase/proposals is intentional. Do not move into
-- supabase/migrations or execute until the disposable PostgreSQL 17 gates pass.
--
-- PWA Studio: owner-scoped generation jobs + transactional outbox.
-- This first tranche deliberately does NOT add scene links, credits, pricing,
-- provider calls, worker leases, Storage writes, or payment functionality.

begin;

create extension if not exists pgcrypto;

do $$
declare
  v_projects regclass := to_regclass('public.projects');
  v_id_type text;
  v_id_nullable text;
  v_owner_type text;
  v_owner_nullable text;
begin
  if v_projects is null then
    raise exception 'Prerequisite missing: public.projects';
  end if;

  select data_type, is_nullable
    into v_id_type, v_id_nullable
  from information_schema.columns
  where table_schema='public' and table_name='projects' and column_name='id';

  select data_type, is_nullable
    into v_owner_type, v_owner_nullable
  from information_schema.columns
  where table_schema='public' and table_name='projects' and column_name='owner_id';

  if v_id_type is distinct from 'uuid'
     or v_id_nullable is distinct from 'NO'
     or v_owner_type is distinct from 'uuid'
     or v_owner_nullable is distinct from 'NO'
     or not exists (
       select 1
       from pg_constraint
       where conrelid=v_projects
         and contype='p'
         and conkey=array[
           (select attnum from pg_attribute
            where attrelid=v_projects and attname='id' and not attisdropped)
         ]::smallint[]
     ) then
    raise exception 'Expected public.projects(id uuid PRIMARY KEY, owner_id uuid NOT NULL); found id type %, id nullable %, owner_id type %, owner_id nullable %',
      v_id_type, v_id_nullable, v_owner_type, v_owner_nullable;
  end if;

  if to_regclass('public.generation_jobs') is not null
     or to_regclass('public.outbox_events') is not null then
    raise exception 'generation_jobs or outbox_events already exists; inspect and reconcile schema before applying this proposal';
  end if;
end;
$$;

-- Required for the owner-bound composite FK below. It is intentionally
-- redundant with the projects primary key on id, but enforces project ownership
-- as part of the relationship rather than relying on API-only checks.
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid='public.projects'::regclass
      and conname='projects_id_owner_id_generation_key'
  ) then
    alter table public.projects
      add constraint projects_id_owner_id_generation_key unique (id, owner_id);
  end if;
end;
$$;

create table public.generation_jobs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  project_id uuid,
  job_type text not null check (job_type in (
    'image_generation','video_generation','audio_generation',
    'speech_generation','ai_processing','media_export'
  )),
  provider text not null check (char_length(btrim(provider)) between 1 and 100),
  model text not null check (char_length(btrim(model)) between 1 and 200),
  status text not null default 'queued'
    check (status in ('queued','succeeded','failed','cancelled')),
  idempotency_key text not null
    check (char_length(idempotency_key) between 8 and 200),
  request_hash text not null
    check (request_hash ~ '^[0-9a-f]{64}$'),
  request_snapshot jsonb not null default '{}'::jsonb
    check (jsonb_typeof(request_snapshot)='object'),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz,
  constraint generation_jobs_user_idempotency_key
    unique (user_id, idempotency_key),
  constraint generation_jobs_project_owner_fkey
    foreign key (project_id, user_id)
    references public.projects (id, owner_id)
    on delete set null (project_id),
  constraint generation_jobs_terminal_timestamp check (
    (status in ('succeeded','failed','cancelled') and completed_at is not null)
    or (status not in ('succeeded','failed','cancelled') and completed_at is null)
  )
);

create index generation_jobs_user_history_idx
  on public.generation_jobs(user_id, created_at desc);
create index generation_jobs_queue_idx
  on public.generation_jobs(created_at)
  where status='queued';
create index generation_jobs_project_history_idx
  on public.generation_jobs(project_id, created_at desc)
  where project_id is not null;

alter table public.generation_jobs enable row level security;
revoke all on public.generation_jobs from anon, authenticated;
grant select on public.generation_jobs to authenticated;
grant all on public.generation_jobs to service_role;

create policy "Users read own generation jobs"
  on public.generation_jobs
  for select to authenticated
  using (auth.uid() = user_id);

create table public.outbox_events (
  id bigint generated always as identity primary key,
  event_id uuid not null default gen_random_uuid() unique,
  aggregate_type text not null check (aggregate_type='generation_job'),
  aggregate_id uuid not null references public.generation_jobs(id) on delete cascade,
  event_type text not null check (event_type='generation_job.created'),
  payload jsonb not null default '{}'::jsonb
    check (jsonb_typeof(payload)='object'),
  available_at timestamptz not null default now(),
  published_at timestamptz,
  delivery_attempts integer not null default 0 check (delivery_attempts>=0),
  created_at timestamptz not null default now(),
  constraint outbox_events_aggregate_event_type_key
    unique (aggregate_id, event_type)
);

create index outbox_events_pending_idx
  on public.outbox_events(available_at,id)
  where published_at is null;

alter table public.outbox_events enable row level security;
revoke all on public.outbox_events from anon, authenticated;
grant all on public.outbox_events to service_role;

-- Atomic admission, idempotent per owner. This RPC does not charge credits
-- and does not call any provider. It is service-role-only.
create function public.create_generation_job_with_outbox(
  p_user_id uuid,
  p_project_id uuid,
  p_job_type text,
  p_provider text,
  p_model text,
  p_idempotency_key text,
  p_request_hash text,
  p_request_snapshot jsonb default '{}'::jsonb
)
returns table(job_id uuid,event_id uuid,created boolean)
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_job_id uuid;
  v_event_id uuid;
  v_hash text;
  v_project_id uuid;
  v_type text;
  v_provider text;
  v_model text;
  v_snapshot jsonb;
begin
  if p_user_id is null
     or p_job_type not in ('image_generation','video_generation','audio_generation',
                           'speech_generation','ai_processing','media_export')
     or p_provider is null or char_length(btrim(p_provider)) not between 1 and 100
     or p_model is null or char_length(btrim(p_model)) not between 1 and 200
     or p_idempotency_key is null or char_length(p_idempotency_key) not between 8 and 200
     or p_request_hash is null or p_request_hash !~ '^[0-9a-f]{64}$'
     or jsonb_typeof(coalesce(p_request_snapshot,'{}'::jsonb)) is distinct from 'object'
     or octet_length(coalesce(p_request_snapshot,'{}'::jsonb)::text)>65536 then
    raise exception 'Invalid generation job input' using errcode='22023';
  end if;

  insert into public.generation_jobs(
    user_id,project_id,job_type,provider,model,
    idempotency_key,request_hash,request_snapshot
  ) values (
    p_user_id,p_project_id,p_job_type,btrim(p_provider),btrim(p_model),
    p_idempotency_key,p_request_hash,coalesce(p_request_snapshot,'{}'::jsonb)
  )
  on conflict(user_id,idempotency_key) do nothing
  returning id into v_job_id;

  if v_job_id is null then
    select j.id,j.request_hash,j.project_id,j.job_type,j.provider,j.model,j.request_snapshot
      into v_job_id,v_hash,v_project_id,v_type,v_provider,v_model,v_snapshot
    from public.generation_jobs j
    where j.user_id=p_user_id and j.idempotency_key=p_idempotency_key
    for update;

    if not found then
      raise exception 'Idempotency conflict; retry safely' using errcode='40001';
    end if;

    if v_hash is distinct from p_request_hash
       or v_project_id is distinct from p_project_id
       or v_type is distinct from p_job_type
       or v_provider is distinct from btrim(p_provider)
       or v_model is distinct from btrim(p_model)
       or v_snapshot is distinct from coalesce(p_request_snapshot,'{}'::jsonb) then
      raise exception 'Idempotency key reused for a different request' using errcode='22023';
    end if;

    select e.event_id into v_event_id
    from public.outbox_events e
    where e.aggregate_id=v_job_id
      and e.event_type='generation_job.created'
    order by e.id limit 1;

    if v_event_id is null then
      raise exception 'Generation job exists but its admission outbox event is missing; operator reconciliation required'
        using errcode='55000';
    end if;

    return query select v_job_id,v_event_id,false;
    return;
  end if;

  insert into public.outbox_events(aggregate_type,aggregate_id,event_type,payload)
  values('generation_job',v_job_id,'generation_job.created',
         jsonb_build_object('job_id',v_job_id))
  returning outbox_events.event_id into v_event_id;

  return query select v_job_id,v_event_id,true;
end;
$$;

revoke all on function public.create_generation_job_with_outbox(
  uuid,uuid,text,text,text,text,text,jsonb
) from public,anon,authenticated;
grant execute on function public.create_generation_job_with_outbox(
  uuid,uuid,text,text,text,text,text,jsonb
) to service_role;

comment on table public.generation_jobs is
  'Durable owner-scoped generation request. Provider execution and billing are disabled until separately implemented.';
comment on table public.outbox_events is
  'Transactional event queue for generation job admission. Backend service-role only.';
comment on function public.create_generation_job_with_outbox(
  uuid,uuid,text,text,text,text,text,jsonb
) is 'Atomically creates one owner-scoped generation job and one outbox event; no credit debit or provider call.';

commit;
