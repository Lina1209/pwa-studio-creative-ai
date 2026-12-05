-- Structured Mini Cinema scenes and project-scoped characters.
-- Additive only: keep legacy studio_* tables and generation_jobs.scene_id text untouched.
-- Apply only after reviewing the full migration replay and owner-reference constraints.

create table if not exists public.project_scenes (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  project_id uuid not null,
  scene_number integer not null check (scene_number > 0),
  title text not null default '',
  script text not null default '',
  visual_prompt text not null default '',
  duration_seconds integer check (duration_seconds is null or duration_seconds between 1 and 86400),
  status text not null default 'draft'
    check (status in ('draft','ready','queued','processing','completed','failed','archived')),
  settings jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint project_scenes_project_scene_number_uidx unique (project_id, scene_number),
  constraint project_scenes_id_owner_project_uidx unique (id, owner_id, project_id),
  constraint project_scenes_project_owner_fkey
    foreign key (project_id, owner_id)
    references public.projects(id, owner_id)
    on delete cascade
);

create index if not exists project_scenes_owner_project_order_idx
  on public.project_scenes(owner_id, project_id, scene_number);

alter table public.project_scenes enable row level security;
grant select, insert, update, delete on public.project_scenes to authenticated;
drop policy if exists "Users manage own project scenes" on public.project_scenes;
create policy "Users manage own project scenes" on public.project_scenes
  for all to authenticated
  using (auth.uid() = owner_id)
  with check (auth.uid() = owner_id);

create table if not exists public.project_characters (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  project_id uuid not null,
  name text not null check (char_length(name) between 1 and 120),
  description text not null default '',
  reference_asset_id uuid,
  voice_settings jsonb not null default '{}'::jsonb,
  consent_metadata jsonb not null default '{}'::jsonb,
  provenance jsonb not null default '{}'::jsonb,
  version integer not null default 1 check (version > 0),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint project_characters_id_owner_project_uidx unique (id, owner_id, project_id),
  constraint project_characters_project_owner_fkey
    foreign key (project_id, owner_id)
    references public.projects(id, owner_id)
    on delete cascade
);

-- A reference asset, when supplied, must belong to the same owner and project.
create unique index if not exists media_assets_id_owner_project_uidx
  on public.media_assets(id, owner_id, project_id);

alter table public.project_characters
  drop constraint if exists project_characters_reference_asset_owner_project_fkey;
alter table public.project_characters
  add constraint project_characters_reference_asset_owner_project_fkey
  foreign key (reference_asset_id, owner_id, project_id)
  references public.media_assets(id, owner_id, project_id)
  on delete set null (reference_asset_id);

create index if not exists project_characters_owner_project_idx
  on public.project_characters(owner_id, project_id, name);

alter table public.project_characters enable row level security;
grant select, insert, update, delete on public.project_characters to authenticated;
drop policy if exists "Users manage own project characters" on public.project_characters;
create policy "Users manage own project characters" on public.project_characters
  for all to authenticated
  using (auth.uid() = owner_id)
  with check (auth.uid() = owner_id);

create table if not exists public.scene_character_links (
  owner_id uuid not null,
  project_id uuid not null,
  scene_id uuid not null,
  character_id uuid not null,
  role text not null default 'appears_in',
  settings jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  primary key (scene_id, character_id),
  constraint scene_character_links_scene_owner_project_fkey
    foreign key (scene_id, owner_id, project_id)
    references public.project_scenes(id, owner_id, project_id)
    on delete cascade,
  constraint scene_character_links_character_owner_project_fkey
    foreign key (character_id, owner_id, project_id)
    references public.project_characters(id, owner_id, project_id)
    on delete cascade
);

create index if not exists scene_character_links_character_idx
  on public.scene_character_links(owner_id, project_id, character_id);

alter table public.scene_character_links enable row level security;
grant select, insert, update, delete on public.scene_character_links to authenticated;
drop policy if exists "Users manage own scene character links" on public.scene_character_links;
create policy "Users manage own scene character links" on public.scene_character_links
  for all to authenticated
  using (auth.uid() = owner_id)
  with check (auth.uid() = owner_id);

-- Nullable structured reference for new code. The legacy free-text scene_id remains
-- available for backwards compatibility and is deliberately not cast or rewritten.
alter table public.generation_jobs
  add column if not exists project_scene_id uuid;
alter table public.media_assets
  add column if not exists project_scene_id uuid;

-- MATCH SIMPLE would skip a composite FK when project_id is NULL, even if
-- project_scene_id is set. These checks close that nullable-component gap.
alter table public.generation_jobs
  drop constraint if exists generation_jobs_project_scene_requires_project_check;
alter table public.generation_jobs
  add constraint generation_jobs_project_scene_requires_project_check
  check (project_scene_id is null or project_id is not null);

alter table public.media_assets
  drop constraint if exists media_assets_project_scene_requires_project_check;
alter table public.media_assets
  add constraint media_assets_project_scene_requires_project_check
  check (project_scene_id is null or project_id is not null);

create index if not exists generation_jobs_scene_owner_project_idx
  on public.generation_jobs(project_scene_id, owner_id, project_id)
  where project_scene_id is not null;
create index if not exists media_assets_scene_owner_project_idx
  on public.media_assets(project_scene_id, owner_id, project_id)
  where project_scene_id is not null;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.generation_jobs'::regclass
      and conname = 'generation_jobs_project_scene_owner_fkey'
  ) then
    alter table public.generation_jobs
      add constraint generation_jobs_project_scene_owner_fkey
      foreign key (project_scene_id, owner_id, project_id)
      references public.project_scenes(id, owner_id, project_id)
      on delete set null (project_scene_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_project_scene_owner_fkey'
  ) then
    alter table public.media_assets
      add constraint media_assets_project_scene_owner_fkey
      foreign key (project_scene_id, owner_id, project_id)
      references public.project_scenes(id, owner_id, project_id)
      on delete set null (project_scene_id);
  end if;
end;
$$;
