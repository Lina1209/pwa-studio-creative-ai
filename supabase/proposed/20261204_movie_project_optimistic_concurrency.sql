-- PROPOSAL ONLY. Do not apply to production without explicit approval.
-- Atomic optimistic concurrency for Mini Cinema movie project saves.
-- Clients must use public.save_movie_project instead of direct projects.upsert.
-- A stale device receives status=conflict; it cannot overwrite the newer row.

begin;

create or replace function public.save_movie_project(
  p_project jsonb,
  p_expected_updated_at timestamptz default null
)
returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, auth, pg_temp
set row_security = off
as $function$
declare
  v_owner uuid := auth.uid();
  v_id uuid;
  v_now timestamptz := clock_timestamp();
  v_row public.projects%rowtype;
  v_settings jsonb;
begin
  if v_owner is null then
    raise exception 'authentication required' using errcode = '28000';
  end if;

  if p_project is null or jsonb_typeof(p_project) <> 'object'
     or nullif(p_project->>'id', '') is null then
    raise exception 'project payload and id are required' using errcode = '22023';
  end if;

  begin
    v_id := (p_project->>'id')::uuid;
  exception when invalid_text_representation then
    raise exception 'project id must be a UUID' using errcode = '22023';
  end;

  v_settings := coalesce(p_project->'settings', '{}'::jsonb);
  if jsonb_typeof(v_settings) <> 'object' then
    raise exception 'project settings must be a JSON object' using errcode = '22023';
  end if;

  -- Lock by primary key, including rows owned by another account, so an ID collision
  -- cannot be mistaken for a new insert or disclose another owner's project.
  select * into v_row
  from public.projects
  where id = v_id
  for update;

  if found then
    if v_row.owner_id is distinct from v_owner or v_row.project_type is distinct from 'movie' then
      return jsonb_build_object('status', 'conflict');
    end if;

    if p_expected_updated_at is null
       or v_row.updated_at is distinct from p_expected_updated_at then
      return jsonb_build_object(
        'status', 'conflict',
        'row', jsonb_build_object('id', v_row.id, 'updated_at', v_row.updated_at)
      );
    end if;

    update public.projects
    set title = left(coalesce(nullif(p_project->>'title', ''), 'Без названия'), 160),
        description = coalesce(p_project->>'description', ''),
        project_type = 'movie',
        status = case when p_project->>'status' = 'ready' then 'ready' else 'draft' end,
        settings = v_settings || jsonb_build_object(
          'cloudUpdatedAt', v_now,
          'updatedAt', v_now
        ),
        updated_at = v_now
    where id = v_id and owner_id = v_owner and project_type = 'movie'
    returning * into v_row;

    return jsonb_build_object('status', 'saved', 'row', jsonb_build_object('id', v_row.id, 'updated_at', v_row.updated_at));
  end if;

  -- First save is insert-only (expected timestamp must be null). ON CONFLICT protects
  -- the narrow race where another device inserts the same UUID after the SELECT.
  if p_expected_updated_at is not null then
    return jsonb_build_object('status', 'conflict');
  end if;

  insert into public.projects (
    id, owner_id, title, description, project_type, status, settings, created_at, updated_at
  )
  values (
    v_id,
    v_owner,
    left(coalesce(nullif(p_project->>'title', ''), 'Без названия'), 160),
    coalesce(p_project->>'description', ''),
    'movie',
    case when p_project->>'status' = 'ready' then 'ready' else 'draft' end,
    v_settings || jsonb_build_object('cloudUpdatedAt', v_now, 'updatedAt', v_now),
    coalesce(nullif(p_project->>'created_at', '')::timestamptz, v_now),
    v_now
  )
  on conflict (id) do nothing
  returning * into v_row;

  if not found then
    select * into v_row from public.projects where id = v_id;
    if found and v_row.owner_id = v_owner and v_row.project_type = 'movie' then
      return jsonb_build_object('status', 'conflict', 'row', jsonb_build_object('id', v_row.id, 'updated_at', v_row.updated_at));
    end if;
    return jsonb_build_object('status', 'conflict');
  end if;

  return jsonb_build_object('status', 'saved', 'row', jsonb_build_object('id', v_row.id, 'updated_at', v_row.updated_at));
end;
$function$;

revoke all on function public.save_movie_project(jsonb, timestamptz) from public;
revoke all on function public.save_movie_project(jsonb, timestamptz) from anon;
revoke all on function public.save_movie_project(jsonb, timestamptz) from service_role;
grant execute on function public.save_movie_project(jsonb, timestamptz) to authenticated;

comment on function public.save_movie_project(jsonb, timestamptz) is
  'Atomically saves one owner-scoped Mini Cinema project only when expected updated_at matches. Returns saved or conflict; never overwrites a newer version.';

commit;
