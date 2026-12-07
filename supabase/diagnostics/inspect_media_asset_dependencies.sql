-- PWA Studio: read-only media_assets compatibility and dependency audit.
-- Safe to run in Supabase SQL Editor: this script performs SELECT/DO NOTICE only.
-- It does not alter tables, rows, policies, buckets, or Storage objects.

-- 1) Confirm the actual media_assets columns. Compare this output with migrations
-- 0013, 0023 and 0024 before applying any pending migration.
select
  column_name,
  data_type,
  is_nullable,
  column_default
from information_schema.columns
where table_schema = 'public'
  and table_name = 'media_assets'
order by ordinal_position;

-- 2) Show constraints and indexes that can affect inserts/deletes.
select
  c.conname as constraint_name,
  c.contype as constraint_type,
  pg_get_constraintdef(c.oid) as definition
from pg_constraint c
join pg_class t on t.oid = c.conrelid
join pg_namespace n on n.oid = t.relnamespace
where n.nspname = 'public'
  and t.relname = 'media_assets'
order by c.contype, c.conname;

select indexname, indexdef
from pg_indexes
where schemaname = 'public'
  and tablename = 'media_assets'
order by indexname;

-- 3) Discover every declared foreign key that points to media_assets.
-- This is important before implementing physical deletion.
select
  src_ns.nspname as referencing_schema,
  src.relname as referencing_table,
  src_col.attname as referencing_column,
  fk.conname as foreign_key_name,
  pg_get_constraintdef(fk.oid) as definition
from pg_constraint fk
join pg_class src on src.oid = fk.conrelid
join pg_namespace src_ns on src_ns.oid = src.relnamespace
join pg_class dst on dst.oid = fk.confrelid
join pg_namespace dst_ns on dst_ns.oid = dst.relnamespace
join lateral unnest(fk.conkey) with ordinality as src_key(attnum, ord) on true
join lateral unnest(fk.confkey) with ordinality as dst_key(attnum, ord)
  on dst_key.ord = src_key.ord
join pg_attribute src_col on src_col.attrelid = src.oid and src_col.attnum = src_key.attnum
join pg_attribute dst_col on dst_col.attrelid = dst.oid and dst_col.attnum = dst_key.attnum
where fk.contype = 'f'
  and dst_ns.nspname = 'public'
  and dst.relname = 'media_assets'
order by referencing_schema, referencing_table, referencing_column;

-- 4) Check canonical-column readiness without assuming all columns exist.
-- Results are emitted as NOTICE messages; a missing column is reported, not fatal.
do $$
declare
  has_owner boolean;
  has_name boolean;
  has_type boolean;
  has_path boolean;
  has_metadata boolean;
  bad_rows bigint;
  total_rows bigint;
begin
  select exists(select 1 from information_schema.columns
    where table_schema='public' and table_name='media_assets' and column_name='owner_id') into has_owner;
  select exists(select 1 from information_schema.columns
    where table_schema='public' and table_name='media_assets' and column_name='file_name') into has_name;
  select exists(select 1 from information_schema.columns
    where table_schema='public' and table_name='media_assets' and column_name='file_type') into has_type;
  select exists(select 1 from information_schema.columns
    where table_schema='public' and table_name='media_assets' and column_name='storage_path') into has_path;
  select exists(select 1 from information_schema.columns
    where table_schema='public' and table_name='media_assets' and column_name='metadata') into has_metadata;

  if to_regclass('public.media_assets') is null then
    raise notice 'media_assets table does not exist.';
    return;
  end if;

  if has_name and has_type and has_path then
    execute 'select count(*) from public.media_assets' into total_rows;
    execute $q$
      select count(*) from public.media_assets
      where file_name is null or btrim(file_name) = ''
         or file_type is null or btrim(file_type) = ''
         or storage_path is null or btrim(storage_path) = ''
    $q$ into bad_rows;
    raise notice 'media_assets rows: %, rows missing canonical name/type/path: %',
      total_rows, bad_rows;
  else
    raise notice 'Canonical columns incomplete: file_name=%, file_type=%, storage_path=%',
      has_name, has_type, has_path;
  end if;

  if has_owner and has_metadata then
    raise notice 'Owner and metadata columns are present; upload byte totals can be checked.';
  else
    raise notice 'Owner/metadata columns are incomplete: owner_id=%, metadata=%',
      has_owner, has_metadata;
  end if;
end $$;

-- 5) Estimate recorded media bytes per owner from the canonical uploader's
-- metadata.size_bytes field. This is metadata-only and does not inspect Storage.
do $$
declare
  has_owner boolean;
  has_metadata boolean;
  has_table boolean;
  row record;
begin
  has_table := to_regclass('public.media_assets') is not null;
  select exists(select 1 from information_schema.columns
    where table_schema='public' and table_name='media_assets' and column_name='owner_id') into has_owner;
  select exists(select 1 from information_schema.columns
    where table_schema='public' and table_name='media_assets' and column_name='metadata') into has_metadata;
  if has_table and has_owner and has_metadata then
    for row in execute $q$
      select owner_id,
             count(*) as asset_count,
             coalesce(sum(nullif(metadata->>'size_bytes','')::numeric),0) as recorded_bytes
      from public.media_assets
      group by owner_id
      order by recorded_bytes desc
      limit 100
    $q$
    loop
      raise notice 'owner_id=%, assets=%, recorded_bytes=%',
        row.owner_id, row.asset_count, row.recorded_bytes;
    end loop;
  else
    raise notice 'Skipping byte estimate: media_assets, owner_id, or metadata is missing.';
  end if;
end $$;
