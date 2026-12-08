-- Private personal image collections. No public access or automatic asset deletion.
create table if not exists public.media_asset_collections (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null references auth.users(id) on delete cascade,
 name text not null check (char_length(name) between 1 and 60),
 created_at timestamptz not null default now()
);
create unique index if not exists media_asset_collections_owner_name_unique on public.media_asset_collections(owner_id, lower(name));
create index if not exists media_asset_collections_owner_created_idx on public.media_asset_collections(owner_id, created_at desc);
create table if not exists public.media_asset_collection_items (
 id uuid primary key default gen_random_uuid(),
 owner_id uuid not null references auth.users(id) on delete cascade,
 collection_id uuid not null references public.media_asset_collections(id) on delete cascade,
 asset_id uuid not null references public.media_assets(id) on delete cascade,
 created_at timestamptz not null default now(),
 constraint media_asset_collection_items_unique unique(owner_id, collection_id, asset_id)
);
create index if not exists media_asset_collection_items_owner_collection_idx on public.media_asset_collection_items(owner_id, collection_id);
alter table public.media_asset_collections enable row level security;
alter table public.media_asset_collection_items enable row level security;
-- No client policies: service-role API validates ownership for every operation.
