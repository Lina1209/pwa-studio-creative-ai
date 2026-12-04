-- Disposable Supabase-only fixture. Never apply to a hosted environment.
-- Supabase provides auth.users, auth.uid(), storage schema and API roles.
create extension if not exists pgcrypto;

create table public.projects (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  title text not null default '',
  description text not null default '',
  project_type text not null default 'movie',
  status text not null default 'draft',
  settings jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
alter table public.projects enable row level security;
grant select, insert, update, delete on public.projects to authenticated;
create policy projects_owner_ci on public.projects
for all to authenticated
using (owner_id = (select auth.uid()))
with check (owner_id = (select auth.uid()));

create table public.media_assets (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  project_id uuid references public.projects(id) on delete set null,
  file_name text not null default 'fixture.bin',
  file_type text not null default 'application/octet-stream',
  storage_path text,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
alter table public.media_assets enable row level security;
grant select, insert, update, delete on public.media_assets to authenticated;
create policy media_assets_owner_ci on public.media_assets
for all to authenticated
using (owner_id = (select auth.uid()))
with check (owner_id = (select auth.uid()));

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('studio-media', 'studio-media', false, 52428800, array['text/plain','application/octet-stream'])
on conflict (id) do update
set public = false, file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists studio_media_owner_select_ci on storage.objects;
create policy studio_media_owner_select_ci on storage.objects
for select to authenticated
using (bucket_id = 'studio-media' and (storage.foldername(name))[1] = (select auth.uid())::text);

drop policy if exists studio_media_owner_insert_ci on storage.objects;
create policy studio_media_owner_insert_ci on storage.objects
for insert to authenticated
with check (bucket_id = 'studio-media' and (storage.foldername(name))[1] = (select auth.uid())::text);

drop policy if exists studio_media_owner_update_ci on storage.objects;
create policy studio_media_owner_update_ci on storage.objects
for update to authenticated
using (bucket_id = 'studio-media' and (storage.foldername(name))[1] = (select auth.uid())::text)
with check (bucket_id = 'studio-media' and (storage.foldername(name))[1] = (select auth.uid())::text);

drop policy if exists studio_media_owner_delete_ci on storage.objects;
create policy studio_media_owner_delete_ci on storage.objects
for delete to authenticated
using (bucket_id = 'studio-media' and (storage.foldername(name))[1] = (select auth.uid())::text);
