-- Assertions for the disposable 0001 -> 0022 migration test.
do $$
declare
  character_row record;
  owner_fk_exists boolean;
begin
  select user_id, owner_id, project_id, name, description,
         reference_image_path, voice_settings, appearance_notes,
         is_archived, created_at, updated_at
    into character_row
  from public.studio_characters
  where id = '30000000-0000-0000-0000-000000000001';

  if not found then
    raise exception 'Legacy studio_characters row was lost';
  end if;
  if character_row.user_id is distinct from character_row.owner_id then
    raise exception 'owner_id was not backfilled from legacy user_id';
  end if;
  if character_row.project_id is distinct from '20000000-0000-0000-0000-000000000001'::uuid
     or character_row.name <> 'Legacy character'
     or character_row.description <> 'Keep this description'
     or character_row.reference_image_path <> '10000000-0000-0000-0000-000000000001/reference/portrait.png'
     or character_row.voice_settings <> '{"voice":"legacy-voice"}'::jsonb then
    raise exception 'A legacy character field was not preserved';
  end if;
  if character_row.appearance_notes is null
     or character_row.is_archived is null
     or character_row.updated_at is null then
    raise exception 'New compatibility fields were not populated';
  end if;

  select exists (
    select 1
    from pg_constraint c
    join pg_attribute a
      on a.attrelid = c.conrelid
     and a.attnum = any(c.conkey)
    where c.conrelid = 'public.studio_characters'::regclass
      and c.contype = 'f'
      and c.confrelid = 'auth.users'::regclass
      and a.attname = 'owner_id'
  ) into owner_fk_exists;
  if not owner_fk_exists then
    raise exception 'owner_id foreign key to auth.users is missing';
  end if;

  if not exists (
    select 1 from pg_policies
    where schemaname = 'public'
      and tablename = 'studio_characters'
      and policyname = 'Users manage own characters'
  ) then
    raise exception 'Legacy user_id RLS policy was not preserved';
  end if;
  if not (
    select relrowsecurity
    from pg_class
    where oid = 'public.studio_characters'::regclass
  ) then
    raise exception 'RLS was disabled on studio_characters';
  end if;
end
$$;

insert into public.media_assets (id)
values ('40000000-0000-0000-0000-000000000001');

insert into public.studio_character_references (owner_id, character_id, asset_id)
values (
  '10000000-0000-0000-0000-000000000001',
  '30000000-0000-0000-0000-000000000001',
  '40000000-0000-0000-0000-000000000001'
);

do $$
begin
  if not exists (
    select 1 from public.studio_character_references
    where owner_id = '10000000-0000-0000-0000-000000000001'
      and character_id = '30000000-0000-0000-0000-000000000001'
      and asset_id = '40000000-0000-0000-0000-000000000001'
  ) then
    raise exception 'Owner-scoped character reference could not be stored';
  end if;
end
$$;
