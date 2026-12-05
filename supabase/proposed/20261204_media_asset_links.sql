-- PROPOSAL ONLY. Depends on 20261204_media_library_canonical_assets.sql.
-- Creates reusable links from one canonical asset into multiple PWA Studio workspaces.
-- No Storage objects are copied, moved or deleted by this migration.

begin;

create table if not exists public.media_asset_links (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  asset_id uuid not null references public.media_assets(id) on delete restrict,
  -- Deleting a project removes only its workspace links; canonical media assets remain untouched.
  project_id uuid references public.projects(id) on delete cascade,
  workspace_key text not null check (workspace_key in (
    'mini_cinema','image_studio','video_studio','audio_studio','music_studio',
    'editor','advertising','coaching','education','social_video','afisha',
    'script_scenes','prompt_studio','character_studio','other'
  )),
  relation_type text not null check (relation_type in (
    'input','reference','output','attachment','cover','soundtrack'
  )),
  display_order integer not null default 0 check (display_order >= 0),
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

-- Exact equivalent links are unique, including the nullable-project case.
-- Two partial indexes avoid NULL-distinct behavior in ordinary UNIQUE indexes.
do $$
begin
  if exists (
    select 1 from public.media_asset_links
    group by owner_id, asset_id, project_id, workspace_key, relation_type
    having count(*) > 1
  ) then
    raise exception 'Duplicate media_asset_links exist; reconcile them before adding uniqueness';
  end if;
end;
$$;

create unique index if not exists uq_media_asset_links_with_project
  on public.media_asset_links(owner_id, asset_id, project_id, workspace_key, relation_type)
  where project_id is not null;
create unique index if not exists uq_media_asset_links_without_project
  on public.media_asset_links(owner_id, asset_id, workspace_key, relation_type)
  where project_id is null;

create index if not exists idx_media_asset_links_owner_workspace
  on public.media_asset_links(owner_id, workspace_key, created_at desc);
create index if not exists idx_media_asset_links_asset
  on public.media_asset_links(owner_id, asset_id);
create index if not exists idx_media_asset_links_project
  on public.media_asset_links(owner_id, project_id)
  where project_id is not null;

alter table public.media_asset_links enable row level security;
revoke all on table public.media_asset_links from anon;
grant select, insert, update, delete on table public.media_asset_links to authenticated;
grant all on table public.media_asset_links to service_role;

drop policy if exists media_asset_links_owner on public.media_asset_links;
create policy media_asset_links_owner on public.media_asset_links
for all to authenticated
using (owner_id = (select auth.uid()))
with check (owner_id = (select auth.uid()));

create or replace function public.enforce_media_asset_link_owner_references()
returns trigger
language plpgsql
set search_path = pg_catalog, public
as $$
declare
  v_asset_owner uuid;
  v_asset_archived_at timestamptz;
  v_project_owner uuid;
begin
  -- Lock the asset row until this transaction ends. An archive UPDATE must
  -- wait, so an asset cannot become archived between this check and link insert.
  select a.owner_id, a.archived_at
    into v_asset_owner, v_asset_archived_at
  from public.media_assets a
  where a.id = new.asset_id
  for share;

  if v_asset_owner is null or v_asset_owner <> new.owner_id then
    raise exception 'asset does not belong to media link owner'
      using errcode = '23514';
  end if;

  if v_asset_archived_at is not null then
    raise exception 'archived assets cannot receive new workspace links'
      using errcode = '23514';
  end if;

  if new.project_id is not null then
    select p.owner_id into v_project_owner
    from public.projects p
    where p.id = new.project_id;

    if v_project_owner is null or v_project_owner <> new.owner_id then
      raise exception 'project does not belong to media link owner'
        using errcode = '23514';
    end if;
  end if;

  return new;
end;
$$;

drop trigger if exists trg_media_asset_links_owner_references on public.media_asset_links;
create trigger trg_media_asset_links_owner_references
before insert or update of owner_id, asset_id, project_id
on public.media_asset_links
for each row execute function public.enforce_media_asset_link_owner_references();

comment on table public.media_asset_links is
  'Owner-scoped workspace references to canonical media assets; deleting a link never deletes the asset.';

commit;
