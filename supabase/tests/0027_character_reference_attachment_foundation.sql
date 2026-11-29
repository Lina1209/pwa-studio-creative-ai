\set ON_ERROR_STOP on

begin;

-- Feature-only attachment foundation checks. Runs only on disposable CI PostgreSQL.
select set_config('pwa.test.owner_id', :'PWA_TEST_OWNER_ID', true);

do $$
declare
  v_default text;
  v_not_null boolean;
  v_rls boolean;
  v_owner uuid := current_setting('pwa.test.owner_id')::uuid;
  v_legacy_asset uuid := '33333333-3333-4333-8333-333333333333';
  v_legacy_character uuid := '22222222-2222-4222-8222-222222222222';
  v_new_asset uuid := '44444444-4444-4444-8444-444444444444';
begin
  if to_regclass('public.character_reference_attach_receipts') is null then
    raise exception 'attach receipt table was not created';
  end if;

  select pg_get_expr(d.adbin, d.adrelid)
    into v_default
  from pg_attribute a
  join pg_class c on c.oid = a.attrelid
  join pg_namespace n on n.oid = c.relnamespace
  left join pg_attrdef d on d.adrelid = c.oid and d.adnum = a.attnum
  where n.nspname = 'public'
    and c.relname = 'media_assets'
    and a.attname = 'attachment_status'
    and not a.attisdropped;

  if v_default is distinct from '''staged''::text' then
    raise exception 'media_assets.attachment_status default mismatch: %', v_default;
  end if;

  select a.attnotnull
    into v_not_null
  from pg_attribute a
  where a.attrelid = 'public.media_assets'::regclass
    and a.attname = 'attachment_status'
    and not a.attisdropped;

  if v_not_null is distinct from true then
    raise exception 'attachment_status must be NOT NULL';
  end if;

  select c.relrowsecurity
    into v_rls
  from pg_class c
  where c.oid = 'public.character_reference_attach_receipts'::regclass;

  if v_rls is distinct from true then
    raise exception 'receipt table RLS must be enabled';
  end if;

  if has_table_privilege('authenticated', 'public.character_reference_attach_receipts', 'SELECT')
     or has_table_privilege('authenticated', 'public.character_reference_attach_receipts', 'INSERT')
     or has_table_privilege('anon', 'public.character_reference_attach_receipts', 'SELECT')
     or has_table_privilege('anon', 'public.character_reference_attach_receipts', 'INSERT') then
    raise exception 'browser roles must not access attach receipts';
  end if;

  if not has_table_privilege('service_role', 'public.character_reference_attach_receipts', 'SELECT')
     or not has_table_privilege('service_role', 'public.character_reference_attach_receipts', 'INSERT') then
    raise exception 'service_role must have receipt table access';
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_attachment_status_check'
  ) then
    raise exception 'attachment lifecycle constraint is missing';
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_attachment_metadata_shape'
  ) then
    raise exception 'attachment metadata shape constraint is missing';
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.character_reference_attach_receipts'::regclass
      and conname = 'character_reference_attach_receipts_owner_operation_unique'
  ) then
    raise exception 'owner/operation idempotency constraint is missing';
  end if;

  if not exists (
    select 1 from public.media_assets
    where id = v_legacy_asset
      and owner_id = v_owner
      and character_id = v_legacy_character
      and attachment_status = 'reconciliation_required'
  ) then
    raise exception 'pre-existing media fixture was not quarantined by migration';
  end if;

  -- A newly inserted media row must default to staged and remain unattached.
  insert into public.media_assets(
    id, owner_id, character_id, file_name, file_type, bucket, status,
    storage_path, metadata, version, operation_id, size_bytes,
    content_sha256, width, height
  ) values (
    v_new_asset, v_owner, v_legacy_character, 'staged-default.png',
    'image/png', 'studio-media', 'ready',
    v_owner::text || '/characters/' || v_legacy_character::text ||
      '/66666666-6666-4666-8666-666666666666.png',
    '{}'::jsonb, 1, '77777777-7777-4777-8777-777777777777',
    128, repeat('a',64), 8, 8
  );

  if not exists (
    select 1 from public.media_assets
    where id = v_new_asset
      and attachment_status = 'staged'
      and attached_at is null
      and attachment_operation_id is null
  ) then
    raise exception 'new media row did not default to unattached staged state';
  end if;

  -- The database must reject a forged attached state without operation metadata.
  begin
    update public.media_assets
    set attachment_status = 'attached'
    where id = v_new_asset;
    raise exception 'attached state without timestamp/operation unexpectedly succeeded';
  exception when check_violation then
    null;
  end;

  if not exists (
    select 1 from public.media_assets
    where id = v_new_asset and attachment_status = 'staged'
  ) then
    raise exception 'failed attached-state mutation was not rolled back';
  end if;
end
$$;

select '0027 character reference attachment foundation: PASS' as result;

rollback;
