-- Synthetic-only PostgreSQL 17 fixture for proposed customer wallet RPCs.
-- No connection to Supabase or production.
create schema if not exists auth;
create table if not exists auth.users(id uuid primary key);
do $$ begin
  create role anon nologin;
exception when duplicate_object then null; end $$;
do $$ begin
  create role authenticated nologin;
exception when duplicate_object then null; end $$;
do $$ begin
  create role service_role nologin;
exception when duplicate_object then null; end $$;
insert into auth.users(id) values
 ('00000000-0000-4000-8000-000000000001'),
 ('00000000-0000-4000-8000-000000000002'),
 ('00000000-0000-4000-8000-000000000003'),
 ('00000000-0000-4000-8000-000000000004'),
 ('00000000-0000-4000-8000-000000000005')
on conflict do nothing;

-- Minimal owner-scoped media metadata table for settlement contract tests.
create table if not exists public.media_assets (
  id uuid primary key,
  owner_id uuid not null references auth.users(id),
  storage_path text not null,
  metadata jsonb not null default '{}'::jsonb
);
