-- Owner-scoped character profiles and references to existing private image assets.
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
