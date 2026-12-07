-- Owner-scoped character profiles and references to existing private image assets.
--
-- Compatibility note:
-- 0001_initial_schema.sql already creates public.studio_characters with the
-- legacy user_id/project_id/reference_image_path/voice_settings columns.
-- CREATE TABLE IF NOT EXISTS does not evolve that table, so add the newer
-- owner-scoped fields explicitly and backfill owner_id from user_id.
-- Keep every legacy column and row: older RLS policies still use user_id.
-- This migration is intentionally re-runnable for the repository's manual
-- SQL Editor workflow; it never drops or rewrites legacy character data.

create table if not exists public.studio_characters (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  name text not null check (char_length(name) between 1 and 80),
  description text not null default '' check (char_length(description) <= 2000),
  appearance_notes text not null default '' check (char_length(appearance_notes) <= 2000),
  is_archived boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- Evolve the legacy 0001 table without removing its original columns.
alter table public.studio_characters
  add column if not exists owner_id uuid,
  add column if not exists appearance_notes text not null default '',
  add column if not exists is_archived boolean not null default false,
  add column if not exists updated_at timestamptz not null default now();

-- Preserve ownership for rows created under the original user_id contract.
do $$
begin
  if exists (
    select 1
    from information_schema.columns
    where table_schema = 'public'
      and table_name = 'studio_characters'
      and column_name = 'user_id'
  ) then
    execute '
      update public.studio_characters
      set owner_id = user_id
      where owner_id is null
    ';
  end if;

  if exists (
    select 1
    from public.studio_characters
    where owner_id is null
  ) then
    raise exception
      'Cannot enforce studio_characters.owner_id: existing rows have no owner_id and could not be mapped from legacy user_id.';
  end if;
end
$$;

alter table public.studio_characters
  alter column owner_id set not null;

-- Avoid adding a duplicate FK when an equivalent owner_id -> auth.users FK
-- already exists under a different constraint name.
do $$
begin
  if not exists (
    select 1
    from pg_constraint as c
    join pg_attribute as a
      on a.attrelid = c.conrelid
     and a.attnum = any(c.conkey)
    where c.conrelid = 'public.studio_characters'::regclass
      and c.contype = 'f'
      and c.confrelid = 'auth.users'::regclass
      and a.attname = 'owner_id'
  ) then
    alter table public.studio_characters
      add constraint studio_characters_owner_id_fkey
      foreign key (owner_id) references auth.users(id) on delete cascade;
  end if;
end
$$;

-- The legacy table also has user_id NOT NULL and an RLS policy based on it.
-- Keep both ownership columns synchronized so legacy inserts (user_id only)
-- and new owner-scoped inserts (owner_id only) continue to work.
do $$
begin
  if exists (
    select 1
    from information_schema.columns
    where table_schema = 'public'
      and table_name = 'studio_characters'
      and column_name = 'user_id'
  ) then
    execute $trigger$
      create or replace function public.sync_studio_character_ownership()
      returns trigger
      language plpgsql
      set search_path = ''
      as $body$
      begin
        if new.owner_id is null and new.user_id is not null then
          new.owner_id := new.user_id;
        elsif new.user_id is null and new.owner_id is not null then
          new.user_id := new.owner_id;
        elsif new.owner_id is distinct from new.user_id then
          raise exception 'studio_characters owner_id and user_id must identify the same user';
        end if;
        return new;
      end;
      $body$
    $trigger$;

    execute 'drop trigger if exists studio_characters_sync_owner on public.studio_characters';
    execute '
      create trigger studio_characters_sync_owner
      before insert or update of owner_id, user_id
      on public.studio_characters
      for each row
      execute function public.sync_studio_character_ownership()
    ';
  end if;
end
$$;

create index if not exists studio_characters_owner_updated_idx
  on public.studio_characters(owner_id, updated_at desc);

create table if not exists public.studio_character_references (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  character_id uuid not null references public.studio_characters(id) on delete cascade,
  asset_id uuid not null references public.media_assets(id) on delete cascade,
  created_at timestamptz not null default now(),
  constraint studio_character_references_unique unique(owner_id, character_id, asset_id)
);
create index if not exists studio_character_references_owner_character_idx
  on public.studio_character_references(owner_id, character_id, created_at asc);

alter table public.studio_characters enable row level security;
alter table public.studio_character_references enable row level security;
-- No client policies: only authenticated server routes using the service role may access these tables.
