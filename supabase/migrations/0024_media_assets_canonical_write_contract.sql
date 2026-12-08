-- Normalize the media_assets write contract without deleting legacy data.
-- Old generator columns remain available for existing readers, but new writers
-- use only owner_id, file_name, file_type, storage_path, project_id, metadata.

do $$
declare
  invalid_rows bigint;
begin
  select count(*) into invalid_rows
  from public.media_assets
  where file_name is null or btrim(file_name) = ''
     or file_type is null or btrim(file_type) = ''
     or storage_path is null or btrim(storage_path) = '';
  if invalid_rows > 0 then
    raise exception 'Cannot enforce canonical media_assets contract: % rows have missing file_name, file_type or storage_path. Backfill or repair these rows first.', invalid_rows;
  end if;
end $$;

alter table public.media_assets
  alter column file_name set not null,
  alter column file_type set not null,
  alter column storage_path set not null;

do $$
declare
  v_column_name text;
begin
  foreach v_column_name in array array[
    'generation_job_id', 'kind', 'bucket_id', 'object_path',
    'mime_type', 'file_size_bytes', 'width', 'height', 'duration_seconds'
  ]
  loop
    if exists (
      select 1 from information_schema.columns as c
      where c.table_schema = 'public'
        and c.table_name = 'media_assets'
        and c.column_name = v_column_name
    ) then
      execute format('alter table public.media_assets alter column %I drop not null', v_column_name);
    end if;
  end loop;
end $$;

create index if not exists media_assets_owner_created_canonical_idx
  on public.media_assets(owner_id, created_at desc);
