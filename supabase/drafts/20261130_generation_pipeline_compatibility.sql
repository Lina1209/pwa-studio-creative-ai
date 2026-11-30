-- PWA Studio — PROPOSED additive generator schema compatibility
-- STATUS: DRAFT ONLY. DO NOT APPLY TO PRODUCTION.
-- Reason: live migration baseline is not reconciled; repository contains duplicate
-- migration prefixes and the expected Supabase migration-history table was not found.
-- This file is intentionally outside supabase/migrations/ so deployment tooling
-- cannot apply it automatically.
--
-- Preconditions before any use:
-- 1) Reconcile the live schema and migration history.
-- 2) Run against a disposable clone of the live schema.
-- 3) Review grants, RLS, existing media_assets policies, and every dependent client.
-- 4) Take a verified backup and obtain explicit production-change approval.

begin;

-- Preserve the existing media_assets legacy columns and add the generator contract.
alter table public.media_assets
  add column if not exists generation_job_id uuid,
  add column if not exists kind text,
  add column if not exists bucket_id text,
  add column if not exists object_path text,
  add column if not exists mime_type text,
  add column if not exists file_size_bytes bigint,
  add column if not exists width integer,
  add column if not exists height integer,
  add column if not exists duration_seconds numeric(12,3);

-- Validate only newly populated generator metadata; legacy rows may remain NULL.
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_kind_check'
  ) then
    alter table public.media_assets
      add constraint media_assets_kind_check
      check (kind is null or kind in ('image','video','audio','subtitle','other'));
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_bucket_id_check'
  ) then
    alter table public.media_assets
      add constraint media_assets_bucket_id_check
      check (bucket_id is null or bucket_id = 'studio-media');
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_file_size_bytes_check'
  ) then
    alter table public.media_assets
      add constraint media_assets_file_size_bytes_check
      check (file_size_bytes is null or file_size_bytes > 0);
  end if;
end $$;

create unique index if not exists media_assets_bucket_object_path_unique
  on public.media_assets(bucket_id, object_path)
  where bucket_id is not null and object_path is not null;

create index if not exists media_assets_generation_job_idx
  on public.media_assets(generation_job_id)
  where generation_job_id is not null;

-- The job table is server-managed. Authenticated users may read only their own
-- rows; inserts and state transitions must be performed by trusted server code.
create table if not exists public.generation_jobs (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  project_id uuid references public.projects(id) on delete set null,
  scene_id text,
  kind text not null check (kind in ('image','video','speech','music','sound_effect','render')),
  provider text,
  model text,
  status text not null default 'awaiting_confirmation'
    check (status in ('awaiting_confirmation','queued','processing','succeeded','failed','cancelled')),
  prompt text not null check (char_length(prompt) between 1 and 12000),
  settings jsonb not null default '{}'::jsonb,
  estimated_cost_usd numeric(12,6),
  actual_cost_usd numeric(12,6),
  currency text not null default 'USD' check (currency = 'USD'),
  confirmation_required boolean not null default true,
  confirmed_at timestamptz,
  provider_job_id text,
  error_code text,
  error_message text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz,
  constraint generation_jobs_confirmation_before_queue
    check (status not in ('queued','processing','succeeded') or confirmed_at is not null)
);

create index if not exists generation_jobs_owner_created_idx
  on public.generation_jobs(owner_id, created_at desc);
create index if not exists generation_jobs_status_created_idx
  on public.generation_jobs(status, created_at)
  where status in ('queued','processing');

-- Keep this FK additive and idempotent. If the constraint already exists under
-- another name, reconcile manually rather than creating a duplicate relationship.
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_generation_job_id_fkey'
  ) then
    alter table public.media_assets
      add constraint media_assets_generation_job_id_fkey
      foreign key (generation_job_id)
      references public.generation_jobs(id)
      on delete set null;
  end if;
end $$;

-- Close direct browser write access to media metadata. Current main has no
-- direct browser CRUD path for media_assets; uploads and metadata mutations must
-- go through trusted server code. Preserve owner-scoped reads for the library.
do $$
declare
  policy_row record;
begin
  for policy_row in
    select policyname
    from pg_policies
    where schemaname = 'public'
      and tablename = 'media_assets'
      and 'authenticated' = any(roles)
      and cmd in ('ALL','INSERT','UPDATE','DELETE')
  loop
    execute format('drop policy %I on public.media_assets', policy_row.policyname);
  end loop;
end $$;

drop policy if exists "Users read own media assets" on public.media_assets;
create policy "Users read own media assets" on public.media_assets
  for select to authenticated using (auth.uid() = owner_id);

revoke insert, update, delete on public.media_assets from authenticated;
grant select on public.media_assets to authenticated;
grant all on public.media_assets to service_role;

alter table public.generation_jobs enable row level security;
drop policy if exists "Users manage own generation jobs" on public.generation_jobs;
drop policy if exists "Users read own generation jobs" on public.generation_jobs;
create policy "Users read own generation jobs" on public.generation_jobs
  for select to authenticated using (auth.uid() = owner_id);

revoke insert, update, delete on public.generation_jobs from authenticated;
grant select on public.generation_jobs to authenticated;
grant all on public.generation_jobs to service_role;

commit;

-- IMPORTANT FOLLOW-UP:
-- This draft does not implement quote-token expiry/atomic consumption, wallet
-- reservation/refunds, durable worker recovery, or provider billing reconciliation.
-- Do not enable paid generation until those controls are implemented and tested.
