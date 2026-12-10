-- Canonical character library contract.
-- Keep the legacy studio_characters table intact; the application uses public.characters.
-- Additive only: no existing rows or storage objects are deleted.

create table if not exists public.characters (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 80),
  description text not null default '' check (char_length(description) <= 2000),
  avatar_url text,
  reference_data jsonb not null default '{}'::jsonb,
  appearance_notes text not null default '' check (char_length(appearance_notes) <= 2000),
  is_archived boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table public.characters
  add column if not exists appearance_notes text not null default '',
  add column if not exists is_archived boolean not null default false,
  add column if not exists updated_at timestamptz not null default now();

create index if not exists characters_owner_updated_idx
  on public.characters(owner_id, updated_at desc);

-- Historical migration 0013 used mime_type/object_path; the current project
-- database uses file_type/storage_path. Add aliases and backfill old rows.
alter table public.media_assets
  add column if not exists file_name text,
  add column if not exists file_type text,
  add column if not exists storage_path text;

do $$
begin
  if exists (
    select 1 from information_schema.columns
    where table_schema = 'public' and table_name = 'media_assets' and column_name = 'object_path'
  ) and exists (
    select 1 from information_schema.columns
    where table_schema = 'public' and table_name = 'media_assets' and column_name = 'mime_type'
  ) then
    execute $sql$
      update public.media_assets
      set file_name = coalesce(file_name, nullif(regexp_replace(object_path, '^.*/', ''), '')),
          file_type = coalesce(file_type, mime_type),
          storage_path = coalesce(storage_path, object_path)
      where file_name is null or file_type is null or storage_path is null
    $sql$;
  end if;
end $$;

-- Every row needs a display name before the canonical write contract is enforced.
-- Prefer its existing object filename; use a stable id-based label only as a last resort.
update public.media_assets
set file_name = coalesce(
  nullif(btrim(file_name), ''),
  nullif(regexp_replace(coalesce(storage_path, ''), '^.*/', ''), ''),
  'asset-' || id::text
)
where file_name is null or btrim(file_name) = '';

create index if not exists media_assets_owner_storage_path_idx
  on public.media_assets(owner_id, storage_path);

create table if not exists public.character_media_references (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  character_id uuid not null references public.characters(id) on delete cascade,
  asset_id uuid not null references public.media_assets(id) on delete cascade,
  created_at timestamptz not null default now(),
  constraint character_media_references_unique unique(owner_id, character_id, asset_id)
);

create index if not exists character_media_references_owner_character_idx
  on public.character_media_references(owner_id, character_id, created_at asc);

alter table public.characters enable row level security;
alter table public.character_media_references enable row level security;

-- Server routes use the service-role key after validating the signed-in owner.
-- No client-side policies are added by this migration.
