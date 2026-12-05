-- Reusable owner-scoped character identities shared by multiple projects.
-- Project-specific snapshots remain in project_characters; this table stores the canonical identity.
-- Additive only. No legacy table migration, production mutation, or provider calls.

create table if not exists public.character_library (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  name text not null check (char_length(trim(name)) between 1 and 120),
  description text not null default '',
  appearance_lock jsonb not null default '{}'::jsonb,
  voice_profile jsonb not null default '{}'::jsonb,
  reference_asset_id uuid,
  consent_metadata jsonb not null default '{}'::jsonb,
  provenance jsonb not null default '{}'::jsonb,
  version integer not null default 1 check (version > 0),
  archived_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint character_library_id_owner_uidx unique (id, owner_id)
);

-- A library reference may be a private media asset not attached to a single project.
create unique index if not exists media_assets_id_owner_uidx
  on public.media_assets(id, owner_id);

alter table public.character_library
  add constraint character_library_reference_asset_owner_fkey
  foreign key (reference_asset_id, owner_id)
  references public.media_assets(id, owner_id)
  on delete set null (reference_asset_id);

create index if not exists character_library_owner_updated_idx
  on public.character_library(owner_id, updated_at desc);

alter table public.character_library enable row level security;
grant select, insert, update, delete on public.character_library to authenticated;
drop policy if exists "Users manage own character library" on public.character_library;
create policy "Users manage own character library" on public.character_library
  for all to authenticated
  using (auth.uid() = owner_id)
  with check (auth.uid() = owner_id);

-- Project characters remain project-specific snapshots. The optional canonical link
-- lets one library identity be reused in any number of the owner's projects.
alter table public.project_characters
  add column if not exists library_character_id uuid;

alter table public.project_characters
  add constraint project_characters_library_owner_fkey
  foreign key (library_character_id, owner_id)
  references public.character_library(id, owner_id)
  on delete set null (library_character_id);

create index if not exists project_characters_library_owner_idx
  on public.project_characters(library_character_id, owner_id)
  where library_character_id is not null;

comment on table public.character_library is
  'Canonical owner-private character identity reusable across projects; project_characters stores per-project snapshots.';
comment on column public.project_characters.library_character_id is
  'Optional owner-scoped link to the reusable canonical character identity.';
