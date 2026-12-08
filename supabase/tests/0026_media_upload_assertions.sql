-- Disposable-database assertions for migration 0026.
-- All writes are rolled back; this does not alter persistent test fixtures.
begin;

do $$
declare
  v_first record;
  v_repeat record;
  v_claim record;
  v_state text;
  v_can_authenticated_execute boolean;
  v_can_service_execute boolean;
begin
  if not exists (
    select 1 from pg_class c
    join pg_namespace n on n.oid = c.relnamespace
    where n.nspname = 'public' and c.relname = 'media_upload_operations'
      and c.relkind = 'r' and c.relrowsecurity
  ) then
    raise exception 'media_upload_operations must exist with RLS enabled';
  end if;

  if not exists (
    select 1 from pg_indexes
    where schemaname = 'public'
      and indexname = 'media_assets_owner_storage_path_unique_idx'
      and indexdef ilike '%UNIQUE%'
  ) then
    raise exception 'unique owner/storage_path index is missing';
  end if;

  select has_function_privilege(
    'authenticated',
    'public.reserve_media_upload(uuid,text,text,text,text,text,uuid,bigint,text)',
    'EXECUTE'
  ) into v_can_authenticated_execute;
  select has_function_privilege(
    'service_role',
    'public.reserve_media_upload(uuid,text,text,text,text,text,uuid,bigint,text)',
    'EXECUTE'
  ) into v_can_service_execute;
  if v_can_authenticated_execute or not v_can_service_execute then
    raise exception 'reserve_media_upload execute grants are not server-only';
  end if;

  select * into v_first
  from public.reserve_media_upload(
    '10000000-0000-0000-0000-000000000001',
    'migration-test-0001',
    repeat('a', 64),
    '10000000-0000-0000-0000-000000000001/uploads/migration-test.png',
    'migration-test.png',
    'image/png',
    null,
    123,
    'image'
  );
  if not v_first.created or v_first.state <> 'uploading' then
    raise exception 'first reservation did not create an uploading operation';
  end if;

  select * into v_repeat
  from public.reserve_media_upload(
    '10000000-0000-0000-0000-000000000001',
    'migration-test-0001',
    repeat('a', 64),
    '10000000-0000-0000-0000/should-not-replace.png',
    'migration-test.png',
    'image/png',
    null,
    123,
    'image'
  );
  if v_repeat.created or v_repeat.object_path <> v_first.object_path then
    raise exception 'repeat reservation did not return the original operation';
  end if;

  begin
    perform * from public.reserve_media_upload(
      '10000000-0000-0000-0000-000000000001',
      'migration-test-0001',
      repeat('b', 64),
      '10000000-0000-0000-0000/another.png',
      'another.png',
      'image/png',
      null,
      123,
      'image'
    );
    raise exception 'expected idempotency key conflict was not raised';
  exception when sqlstate '22023' then
    if sqlerrm <> 'idempotency_key_conflict' then
      raise;
    end if;
  end;

  select * into v_claim
  from public.claim_stale_media_uploads(now() + interval '1 second', 60, 10)
  where idempotency_key = 'migration-test-0001';
  if v_claim.lease_token is null then
    raise exception 'stale operation was not claimed with a lease';
  end if;

  if not public.set_media_upload_state(
    '10000000-0000-0000-0000-000000000001',
    'migration-test-0001',
    'failed',
    null,
    'test_complete',
    v_claim.lease_token
  ) then
    raise exception 'lease-protected state update failed';
  end if;

  select state into v_state
  from public.media_upload_operations
  where owner_id = '10000000-0000-0000-0000-000000000001'
    and idempotency_key = 'migration-test-0001';
  if v_state <> 'failed' then
    raise exception 'operation state did not transition to failed';
  end if;
end $$;

rollback;
