-- Private version histories for generated images. Original media assets are never deleted by this feature.
create table if not exists public.media_asset_version_groups (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  title text not null check (char_length(title) between 1 and 80),
  created_at timestamptz not null default now()
);
create index if not exists media_asset_version_groups_owner_created_idx
  on public.media_asset_version_groups(owner_id, created_at desc);

create table if not exists public.media_asset_versions (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  version_group_id uuid not null references public.media_asset_version_groups(id) on delete cascade,
  asset_id uuid not null references public.media_assets(id) on delete cascade,
  version_number integer not null check (version_number > 0),
  label text not null default '',
  created_at timestamptz not null default now(),
  constraint media_asset_versions_unique_asset unique(owner_id, version_group_id, asset_id),
  constraint media_asset_versions_unique_number unique(owner_id, version_group_id, version_number)
);
create index if not exists media_asset_versions_owner_group_number_idx
  on public.media_asset_versions(owner_id, version_group_id, version_number asc);

alter table public.media_asset_version_groups enable row level security;
alter table public.media_asset_versions enable row level security;
-- No client policies: only the server service-role API can access these tables.
-- API checks collection and asset ownership before every write and read.
