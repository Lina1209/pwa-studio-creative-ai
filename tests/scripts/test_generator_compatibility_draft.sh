#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL must point to the disposable PostgreSQL CI database}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
FIXTURE="$ROOT/tests/postgres/live_media_assets_fixture.sql"
DRAFT="$ROOT/supabase/drafts/20261130_generation_pipeline_compatibility.sql"

psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$FIXTURE"
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 <<'SQL'
insert into auth.users(id) values ('11111111-1111-4111-8111-111111111111');
insert into public.media_assets(owner_id,file_name,file_type,storage_path,metadata)
values ('11111111-1111-4111-8111-111111111111','legacy.png','image/png','legacy/legacy.png','{"source":"pre-migration"}');
SQL

# First application and a second idempotency pass, both only on this disposable DB.
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$DRAFT"
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f "$DRAFT"

psql "$DATABASE_URL" -v ON_ERROR_STOP=1 <<'SQL'
do $$
declare
  legacy_count integer;
  normalized_count integer;
  select_policies integer;
begin
  select count(*) into legacy_count
  from information_schema.columns
  where table_schema='public' and table_name='media_assets'
    and column_name in ('id','owner_id','project_id','file_name','file_type','storage_path','metadata','created_at');
  if legacy_count <> 8 then raise exception 'Legacy media_assets columns were not preserved'; end if;

  select count(*) into normalized_count
  from information_schema.columns
  where table_schema='public' and table_name='media_assets'
    and column_name in ('generation_job_id','kind','bucket_id','object_path','mime_type','file_size_bytes','width','height','duration_seconds');
  if normalized_count <> 9 then raise exception 'Expected all nine normalized media columns'; end if;

  if (select count(*) from public.media_assets where file_name='legacy.png' and storage_path='legacy/legacy.png') <> 1
    then raise exception 'Legacy media row was not preserved'; end if;

  if has_table_privilege('authenticated','public.generation_jobs','SELECT') is not true
     or has_table_privilege('authenticated','public.generation_jobs','INSERT') is true
     or has_table_privilege('authenticated','public.generation_jobs','UPDATE') is true
     or has_table_privilege('authenticated','public.generation_jobs','DELETE') is true
    then raise exception 'generation_jobs authenticated privileges are not SELECT-only'; end if;

  if has_table_privilege('service_role','public.generation_jobs','INSERT') is not true
     or has_table_privilege('service_role','public.generation_jobs','UPDATE') is not true
     or has_table_privilege('service_role','public.generation_jobs','DELETE') is not true
    then raise exception 'service_role lacks intended generation_jobs lifecycle privileges'; end if;

  select count(*) into select_policies
  from pg_policies
  where schemaname='public' and tablename='generation_jobs'
    and cmd='SELECT' and 'authenticated'=any(roles);
  if select_policies <> 1 then raise exception 'Expected exactly one authenticated SELECT policy on generation_jobs'; end if;

  if has_table_privilege('authenticated','public.media_assets','SELECT') is not true
     or has_table_privilege('authenticated','public.media_assets','INSERT') is true
     or has_table_privilege('authenticated','public.media_assets','UPDATE') is true
     or has_table_privilege('authenticated','public.media_assets','DELETE') is true
    then raise exception 'media_assets authenticated privileges are not SELECT-only'; end if;

  if has_table_privilege('service_role','public.media_assets','INSERT') is not true
     or has_table_privilege('service_role','public.media_assets','UPDATE') is not true
     or has_table_privilege('service_role','public.media_assets','DELETE') is not true
    then raise exception 'service_role lacks intended media_assets write privileges'; end if;

  select count(*) into select_policies
  from pg_policies
  where schemaname='public' and tablename='media_assets'
    and cmd='SELECT' and 'authenticated'=any(roles);
  if select_policies <> 1 then raise exception 'Expected exactly one authenticated SELECT policy on media_assets'; end if;
end $$;
SQL

echo "PASS: additive draft preserves legacy data, adds normalized columns, is repeatable, and keeps generation_jobs service-managed."
echo "PASS: authenticated media_assets access is SELECT-only; service_role retains write privileges."
