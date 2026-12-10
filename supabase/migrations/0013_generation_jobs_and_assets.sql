-- PWA Studio: owner-scoped generation jobs and private media asset metadata.
-- Review and apply once in Supabase SQL Editor after earlier migrations. Do not rerun blindly in production.
-- This migration creates the durable contract; it does not call a paid provider.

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
  currency text not null default 'USD',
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

alter table public.generation_jobs enable row level security;
grant select, insert, update, delete on public.generation_jobs to authenticated;
drop policy if exists "Users manage own generation jobs" on public.generation_jobs;
create policy "Users manage own generation jobs" on public.generation_jobs
  for all to authenticated
  using (auth.uid() = owner_id)
  with check (auth.uid() = owner_id);

create table if not exists public.media_assets (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  project_id uuid references public.projects(id) on delete set null,
  generation_job_id uuid references public.generation_jobs(id) on delete set null,
  kind text not null check (kind in ('image','video','audio','subtitle','other')),
  bucket_id text not null default 'studio-media',
  object_path text not null,
  mime_type text not null,
  file_size_bytes bigint not null check (file_size_bytes > 0),
  width integer,
  height integer,
  duration_seconds numeric(12,3),
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique(bucket_id, object_path)
);

create index if not exists media_assets_owner_created_idx
  on public.media_assets(owner_id, created_at desc);
create index if not exists media_assets_project_idx
  on public.media_assets(project_id, created_at desc);

alter table public.media_assets enable row level security;
grant select, insert, update, delete on public.media_assets to authenticated;
-- The canonical project may already have media_assets with file_type/storage_path
-- instead of the legacy bucket_id/object_path pair. Keep its existing owner policy;
-- use the legacy path-prefix policy only on schemas that actually have those columns.
do $migration$
begin
  if exists (
    select 1 from information_schema.columns
    where table_schema = 'public' and table_name = 'media_assets'
      and column_name = 'bucket_id'
  ) and exists (
    select 1 from information_schema.columns
    where table_schema = 'public' and table_name = 'media_assets'
      and column_name = 'object_path'
  ) then
    drop policy if exists "Users manage own media asset metadata" on public.media_assets;
    create policy "Users manage own media asset metadata" on public.media_assets
      for all to authenticated
      using (auth.uid() = owner_id)
      with check (
        auth.uid() = owner_id
        and bucket_id = 'studio-media'
        and split_part(object_path, '/', 1) = auth.uid()::text
      );
  elsif not exists (
    select 1 from pg_policies
    where schemaname = 'public' and tablename = 'media_assets'
      and policyname = 'media_assets_owner'
  ) then
    create policy "Users manage own media asset metadata" on public.media_assets
      for all to authenticated
      using (auth.uid() = owner_id)
      with check (auth.uid() = owner_id);
  end if;
end
$migration$;

-- Provider credentials remain server-side. Storage objects remain private and
-- must continue to use the existing studio-media bucket policies from migration 0005.
