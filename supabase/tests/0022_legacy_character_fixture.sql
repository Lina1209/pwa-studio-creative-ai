-- Seed the legacy character shape created by migration 0001.
-- Run only in the disposable PostgreSQL database created by the workflow.
insert into auth.users (id, raw_user_meta_data)
values (
  '10000000-0000-0000-0000-000000000001',
  '{"display_name":"Migration Test"}'::jsonb
);

insert into public.studio_projects (id, user_id, title)
values (
  '20000000-0000-0000-0000-000000000001',
  '10000000-0000-0000-0000-000000000001',
  'Legacy project must survive'
);

insert into public.studio_characters (
  id, user_id, project_id, name, description,
  reference_image_path, voice_settings
)
values (
  '30000000-0000-0000-0000-000000000001',
  '10000000-0000-0000-0000-000000000001',
  '20000000-0000-0000-0000-000000000001',
  'Legacy character',
  'Keep this description',
  '10000000-0000-0000-0000-000000000001/reference/portrait.png',
  '{"voice":"legacy-voice"}'::jsonb
);
