-- SYNTHETIC TEST FIXTURE ONLY.
-- This is not a schema export and must never be applied to a hosted project.
-- It models only the minimum legacy contract assumed by the proposed SQL.
create extension if not exists pgcrypto;

do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'anon') then create role anon nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
  if not exists (select 1 from pg_roles where rolname = 'service_role') then create role service_role nologin bypassrls; end if;
end
$$;

create schema if not exists auth;
create table if not exists auth.users (
  id uuid primary key
);

grant usage on schema auth to authenticated, anon, service_role;

create or replace function auth.uid()
returns uuid
language sql stable
as $$
  select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
$$;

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
create policy projects_owner_test on public.projects
for all to authenticated
using (owner_id = (select auth.uid()))
with check (owner_id = (select auth.uid()));

-- Synthetic legacy shape; intentionally includes fields required by the API-era proposal.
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
create policy media_assets_owner_test on public.media_assets
for all to authenticated
using (owner_id = (select auth.uid()))
with check (owner_id = (select auth.uid()));
