-- Personal image favorites. This relation never deletes or mutates media assets.
create table if not exists public.media_asset_favorites (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  asset_id uuid not null references public.media_assets(id) on delete cascade,
  created_at timestamptz not null default now(),
  constraint media_asset_favorites_owner_asset_unique unique (owner_id, asset_id)
);

create index if not exists media_asset_favorites_owner_created_idx
  on public.media_asset_favorites (owner_id, created_at desc);

alter table public.media_asset_favorites enable row level security;
-- No client policies: all reads/writes are performed by the authenticated API
-- using the server-only service role after checking media_assets.owner_id.
