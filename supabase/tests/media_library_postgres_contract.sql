-- Database contract assertions against the disposable synthetic fixture.
-- Run after the three proposed SQL files, using psql with ON_ERROR_STOP=1.
\set ON_ERROR_STOP on

insert into auth.users(id) values
 ('10000000-0000-4000-8000-000000000001'),
 ('20000000-0000-4000-8000-000000000002');

insert into public.projects(id, owner_id, title, project_type)
values
 ('10000000-0000-4000-8000-000000000011','10000000-0000-4000-8000-000000000001','Owner A project','movie'),
 ('20000000-0000-4000-8000-000000000022','20000000-0000-4000-8000-000000000002','Owner B project','movie');

insert into public.media_assets(id, owner_id, project_id, storage_path, metadata)
values
 ('10000000-0000-4000-8000-000000000111','10000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000011','10000000-0000-4000-8000-000000000001/a.bin','{"sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}'),
 ('20000000-0000-4000-8000-000000000222','20000000-0000-4000-8000-000000000002','20000000-0000-4000-8000-000000000022','20000000-0000-4000-8000-000000000002/b.bin','{}');

-- Same-owner workspace link succeeds.
insert into public.media_asset_links(owner_id, asset_id, project_id, workspace_key, relation_type)
values ('10000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000111','10000000-0000-4000-8000-000000000011','mini_cinema','input');

-- Equivalent link is rejected by the unique index.
do $$
begin
  begin
    insert into public.media_asset_links(owner_id, asset_id, project_id, workspace_key, relation_type)
    values ('10000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000111','10000000-0000-4000-8000-000000000011','mini_cinema','input');
    raise exception 'duplicate link unexpectedly succeeded';
  exception when unique_violation then null;
  end;
end
$$;

-- Cross-owner project/asset references must fail at the database trigger.
do $$
begin
  begin
    insert into public.media_asset_links(owner_id, asset_id, project_id, workspace_key, relation_type)
    values ('10000000-0000-4000-8000-000000000001','20000000-0000-4000-8000-000000000222','10000000-0000-4000-8000-000000000011','mini_cinema','input');
    raise exception 'cross-owner asset link unexpectedly succeeded';
  exception when check_violation then null;
  end;
  begin
    insert into public.media_asset_links(owner_id, asset_id, project_id, workspace_key, relation_type)
    values ('10000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000111','20000000-0000-4000-8000-000000000022','mini_cinema','input');
    raise exception 'cross-owner project link unexpectedly succeeded';
  exception when check_violation then null;
  end;
end
$$;

-- Archive blocks new links; restoring keeps the canonical asset.
update public.media_assets set archived_at = now()
where id = '10000000-0000-4000-8000-000000000111';
do $$
begin
  begin
    insert into public.media_asset_links(owner_id, asset_id, workspace_key, relation_type)
    values ('10000000-0000-4000-8000-000000000001','10000000-0000-4000-8000-000000000111','editor','input');
    raise exception 'archived asset link unexpectedly succeeded';
  exception when check_violation then null;
  end;
end
$$;
update public.media_assets set archived_at = null
where id = '10000000-0000-4000-8000-000000000111';

-- RLS must expose only the authenticated owner's assets and links.
set role authenticated;
select set_config('request.jwt.claim.sub','10000000-0000-4000-8000-000000000001',false);
do $$
declare v_count integer;
begin
  select count(*) into v_count from public.media_assets;
  if v_count <> 1 then raise exception 'RLS leak or missing owner A asset: expected 1, got %', v_count; end if;
  select count(*) into v_count from public.media_asset_links;
  if v_count <> 1 then raise exception 'RLS leak or missing owner A link: expected 1, got %', v_count; end if;
end
$$;
reset role;

-- Optimistic save: first insert succeeds, stale timestamp conflicts, matching timestamp saves.
set role authenticated;
select set_config('request.jwt.claim.sub','10000000-0000-4000-8000-000000000001',false);
do $$
declare v_first jsonb; v_stamp timestamptz; v_stale jsonb; v_saved jsonb;
begin
  v_first := public.save_movie_project(
    '{"id":"10000000-0000-4000-8000-000000000033","title":"First save","project_type":"movie"}'::jsonb,
    null
  );
  if v_first->>'status' <> 'saved' then raise exception 'initial movie save failed: %', v_first; end if;
  select updated_at into v_stamp from public.projects where id='10000000-0000-4000-8000-000000000033';
  v_stale := public.save_movie_project(
    '{"id":"10000000-0000-4000-8000-000000000033","title":"Stale overwrite"}'::jsonb,
    v_stamp - interval '1 second'
  );
  if v_stale->>'status' <> 'conflict' then raise exception 'stale save was not rejected: %', v_stale; end if;
  v_saved := public.save_movie_project(
    '{"id":"10000000-0000-4000-8000-000000000033","title":"Updated safely"}'::jsonb,
    v_stamp
  );
  if v_saved->>'status' <> 'saved' then raise exception 'matching-version save failed: %', v_saved; end if;
end
$$;
reset role;

-- Removing a workspace link must not remove the canonical asset.
delete from public.media_asset_links
where owner_id='10000000-0000-4000-8000-000000000001'
  and asset_id='10000000-0000-4000-8000-000000000111';
do $$
begin
  if not exists (select 1 from public.media_assets where id='10000000-0000-4000-8000-000000000111') then
    raise exception 'unlink deleted canonical asset';
  end if;
end
$$;

select 'media library PostgreSQL contract assertions passed' as result;
