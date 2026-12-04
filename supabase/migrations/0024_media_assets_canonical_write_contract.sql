-- Normalize the media_assets write contract without deleting legacy data.
-- Old generator columns remain available for existing readers, but new writers
-- use only owner_id, file_name, file_type, storage_path, project_id, metadata.

alter table public.media_assets
  alter column file_name set not null,
  alter column file_type set not null,
  alter column storage_path set not null;

do $$
declare
  column_name text;
begin
  foreach column_name in array array[
    'generation_job_id', 'kind', 'bucket_id', 'object_path',
    'mime_type', 'file_size_bytes', 'width', 'height', 'duration_seconds'
  ]
  loop
    if exists (
      select 1 from information_schema.columns as c
      where c.table_schema = 'public'
        and c.table_name = 'media_assets'
        and c.column_name = column_name
    ) then
      execute format('alter table public.media_assets alter column %I drop not null', column_name);
    end if;
  end loop;
end $$;

create index if not exists media_assets_owner_created_canonical_idx
  on public.media_assets(owner_id, created_at desc);
