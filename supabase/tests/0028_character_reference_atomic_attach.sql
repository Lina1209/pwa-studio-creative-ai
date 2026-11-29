\set ON_ERROR_STOP on

-- Atomic attach transaction tests. Disposable PostgreSQL only; all fixtures roll back.
begin;
select set_config('request.jwt.claim.role','service_role',true);
select set_config('pwa.test.owner_id','11111111-1111-4111-8111-111111111111',true);

create or replace function public.pwa_test_fail_reference_attach_0028()
returns trigger
language plpgsql
as $attach_fn$
begin
  if new.attachment_status='attached' then
    raise exception 'Injected attachment metadata failure' using errcode='PZ028';
  end if;
  return new;
end;
$attach_fn$;

create trigger pwa_test_fail_reference_attach_0028
before update of attachment_status on public.media_assets
for each row execute function public.pwa_test_fail_reference_attach_0028();

do $attach_test$
declare
  v_owner uuid := current_setting('pwa.test.owner_id')::uuid;
  v_source_local_id uuid := gen_random_uuid();
  v_character jsonb;
  v_character_id uuid;
  v_local_reference_id text := gen_random_uuid()::text;
  v_slot_id text := gen_random_uuid()::text;
  v_asset_id uuid := gen_random_uuid();
  v_upload_operation_id uuid := gen_random_uuid();
  v_attach_operation_id uuid := gen_random_uuid();
  v_object_id uuid := gen_random_uuid();
  v_claim_token uuid := gen_random_uuid();
  v_claim jsonb;
  v_upload_result jsonb;
  v_attach_result jsonb;
  v_replay jsonb;
  v_conflict jsonb;
  v_version bigint;
  v_asset_version_before bigint;
  v_asset_version_after bigint;
  v_manifest jsonb;
  v_attachment_status text;
  v_receipt_count bigint;
  v_digest text := repeat('a',64);
  v_path text;
  v_collision_local_id text := gen_random_uuid()::text;
  v_collision_slot_id text := gen_random_uuid()::text;
  v_collision_asset_id uuid := gen_random_uuid();
  v_collision_upload_operation_id uuid := gen_random_uuid();
  v_collision_attach_operation_id uuid := gen_random_uuid();
  v_collision_claim_token uuid := gen_random_uuid();
  v_collision_upload_result jsonb;
  v_collision_claim jsonb;
begin
  if not exists(select 1 from auth.users where id=v_owner) then
    raise exception 'PWA_TEST_OWNER_ID must identify an existing disposable auth user';
  end if;

  v_character := public.pwa_create_character_idempotent(
    v_owner,v_source_local_id,'Atomic attach fixture',null,
    jsonb_build_object('kind','character','representation','2d','referenceImages','[]'::jsonb)
  );
  v_character_id := (v_character->>'id')::uuid;
  v_path := v_owner::text || '/characters/' || v_character_id::text || '/' || v_object_id::text || '.png';

  -- Stage and independently verify bytes through the existing upload pipeline.
  v_upload_result := public.pwa_reserve_character_reference_upload_v2(
    v_owner,v_character_id,v_local_reference_id,v_asset_id,
    v_upload_operation_id,v_upload_operation_id,
    'attach-test-upload-' || v_upload_operation_id::text,
    'atomic-reference.png','image/png','studio-media',v_path,
    128,v_digest,8,8
  );
  if v_upload_result->>'status' <> 'pending_upload' then
    raise exception 'upload reservation did not start pending';
  end if;

  perform public.pwa_mark_character_reference_object_uploaded(
    v_owner,v_asset_id,v_upload_operation_id
  );
  v_claim := public.pwa_claim_media_upload_verification(v_claim_token,120);
  if v_claim->>'asset_id' <> v_asset_id::text
     or v_claim->>'claim_token' <> v_claim_token::text then
    raise exception 'verification event was not claimed';
  end if;
  perform public.pwa_complete_media_upload_verification(
    v_owner,v_asset_id,v_upload_operation_id,v_claim_token,
    v_digest,128,'image/png',8,8
  );

  select version into v_asset_version_before
  from public.media_assets where id=v_asset_id and owner_id=v_owner;

  -- Fingerprint mismatch must leave the verified asset staged and the passport untouched.
  begin
    perform public.pwa_attach_character_reference_v1(
      v_owner,v_character_id,1,v_slot_id,v_local_reference_id,
      gen_random_uuid(),repeat('f',64),128,'image/png','Atomic reference'
    );
    raise exception 'fingerprint mismatch unexpectedly attached';
  exception when check_violation then
    null;
  end;
  select version,reference_data into v_version,v_manifest
  from public.characters where id=v_character_id and owner_id=v_owner;
  select attachment_status into v_attachment_status
  from public.media_assets where id=v_asset_id and owner_id=v_owner;
  if v_version <> 1 or jsonb_array_length(v_manifest->'referenceImages') <> 0
     or v_attachment_status <> 'staged' then
    raise exception 'fingerprint mismatch changed passport or staged asset';
  end if;

  -- Inject failure after passport mutation: the complete RPC statement must roll back.
  begin
    perform public.pwa_attach_character_reference_v1(
      v_owner,v_character_id,1,v_slot_id,v_local_reference_id,
      v_attach_operation_id,v_digest,128,'image/png','Atomic reference'
    );
    raise exception 'injected attachment failure did not fire';
  exception when sqlstate 'PZ028' then
    null;
  end;

  drop trigger pwa_test_fail_reference_attach_0028 on public.media_assets;
  drop function public.pwa_test_fail_reference_attach_0028();

  select version,reference_data into v_version,v_manifest
  from public.characters where id=v_character_id and owner_id=v_owner;
  select attachment_status into v_attachment_status
  from public.media_assets where id=v_asset_id and owner_id=v_owner;
  select version into v_asset_version_after
  from public.media_assets where id=v_asset_id and owner_id=v_owner;
  select count(*) into v_receipt_count
  from public.character_reference_attach_receipts
  where owner_id=v_owner and operation_id=v_attach_operation_id;
  if v_version <> 1 or jsonb_array_length(v_manifest->'referenceImages') <> 0
     or v_attachment_status <> 'staged' or v_receipt_count <> 0
     or v_asset_version_after <> v_asset_version_before then
    raise exception 'failed attachment did not roll back all four records';
  end if;

  -- Successful attach commits the v2 slot, asset state, version and receipt together.
  v_attach_result := public.pwa_attach_character_reference_v1(
    v_owner,v_character_id,1,v_slot_id,v_local_reference_id,
    v_attach_operation_id,v_digest,128,'image/png','Atomic reference'
  );
  if v_attach_result->>'attachment_status' <> 'attached'
     or v_attach_result->>'character_version' <> '2'
     or v_attach_result->>'asset_id' <> v_asset_id::text then
    raise exception 'atomic attach returned an unexpected result: %',v_attach_result;
  end if;

  select version,reference_data into v_version,v_manifest
  from public.characters where id=v_character_id and owner_id=v_owner;
  select attachment_status into v_attachment_status
  from public.media_assets where id=v_asset_id and owner_id=v_owner;
  select version into v_asset_version_after
  from public.media_assets where id=v_asset_id and owner_id=v_owner;
  select count(*) into v_receipt_count
  from public.character_reference_attach_receipts
  where owner_id=v_owner and operation_id=v_attach_operation_id;
  if v_version <> 2
     or jsonb_array_length(v_manifest->'referenceImages') <> 1
     or v_manifest->'referenceImages'->0->>'slot_id' <> v_slot_id
     or v_manifest->'referenceImages'->0->>'asset_local_reference_id' <> v_local_reference_id
     or v_attachment_status <> 'attached'
     or v_asset_version_after <> v_asset_version_before + 1
     or v_receipt_count <> 1 then
    raise exception 'successful attach did not atomically persist manifest, asset and receipt';
  end if;

  -- Exact replay returns the original response without another version increment.
  v_replay := public.pwa_attach_character_reference_v1(
    v_owner,v_character_id,1,v_slot_id,v_local_reference_id,
    v_attach_operation_id,v_digest,128,'image/png','Atomic reference'
  );
  if v_replay is distinct from v_attach_result then
    raise exception 'idempotent replay did not return the original receipt';
  end if;
  select version into v_version from public.characters where id=v_character_id;
  select version into v_asset_version_after
  from public.media_assets where id=v_asset_id and owner_id=v_owner;
  select count(*) into v_receipt_count
  from public.character_reference_attach_receipts
  where owner_id=v_owner and operation_id=v_attach_operation_id;
  if v_version <> 2 or v_asset_version_after <> v_asset_version_before + 1
     or v_receipt_count <> 1 then
    raise exception 'idempotent replay incremented character/media version or duplicated receipt';
  end if;

  -- Reusing the operation ID with changed input is a hard conflict.
  begin
    perform public.pwa_attach_character_reference_v1(
      v_owner,v_character_id,1,v_slot_id,v_local_reference_id,
      v_attach_operation_id,v_digest,128,'image/png','Changed display name'
    );
    raise exception 'changed operation replay unexpectedly succeeded';
  exception when unique_violation then
    null;
  end;

  -- A stale expected version conflicts before changing any attachment state.
  v_conflict := public.pwa_attach_character_reference_v1(
    v_owner,v_character_id,1,gen_random_uuid()::text,gen_random_uuid()::text,
    gen_random_uuid(),v_digest,128,'image/png','Stale version'
  );
  if v_conflict->>'conflict' <> 'true' or v_conflict->>'version' <> '2' then
    raise exception 'stale expected version did not return a conflict';
  end if;

  -- A second verified asset with the same object key is not attachable even
  -- when its local reference ID is different. The manifest must never alias
  -- two logical references to one physical Storage object.
  v_collision_upload_result := public.pwa_reserve_character_reference_upload_v2(
    v_owner,v_character_id,v_collision_local_id,v_collision_asset_id,
    v_collision_upload_operation_id,v_collision_upload_operation_id,
    'attach-collision-upload-' || v_collision_upload_operation_id::text,
    'collision-reference.png','image/png','studio-media',v_path,
    128,v_digest,8,8
  );
  perform public.pwa_mark_character_reference_object_uploaded(
    v_owner,v_collision_asset_id,v_collision_upload_operation_id
  );
  v_collision_claim := public.pwa_claim_media_upload_verification(v_collision_claim_token,120);
  if v_collision_claim->>'asset_id' <> v_collision_asset_id::text then
    raise exception 'duplicate-object-key verification event was not claimed';
  end if;
  perform public.pwa_complete_media_upload_verification(
    v_owner,v_collision_asset_id,v_collision_upload_operation_id,v_collision_claim_token,
    v_digest,128,'image/png',8,8
  );

  begin
    perform public.pwa_attach_character_reference_v1(
      v_owner,v_character_id,2,v_collision_slot_id,v_collision_local_id,
      v_collision_attach_operation_id,v_digest,128,'image/png','Aliased object'
    );
    raise exception 'two logical references sharing one object key unexpectedly attached';
  exception when unique_violation then
    null;
  end;

  select version,reference_data into v_version,v_manifest
  from public.characters where id=v_character_id and owner_id=v_owner;
  select attachment_status into v_attachment_status
  from public.media_assets where id=v_collision_asset_id and owner_id=v_owner;
  select count(*) into v_receipt_count
  from public.character_reference_attach_receipts
  where owner_id=v_owner and operation_id=v_collision_attach_operation_id;
  if v_version <> 2 or jsonb_array_length(v_manifest->'referenceImages') <> 1
     or v_attachment_status <> 'staged' or v_receipt_count <> 0 then
    raise exception 'duplicate object key changed the passport or attachment state';
  end if;

  if has_function_privilege('authenticated',
       'public.pwa_attach_character_reference_v1(uuid,uuid,bigint,text,text,uuid,text,bigint,text,text)','EXECUTE')
     or has_function_privilege('anon',
       'public.pwa_attach_character_reference_v1(uuid,uuid,bigint,text,text,uuid,text,bigint,text,text)','EXECUTE')
     or not has_function_privilege('service_role',
       'public.pwa_attach_character_reference_v1(uuid,uuid,bigint,text,text,uuid,text,bigint,text,text)','EXECUTE') then
    raise exception 'attachment RPC grants do not enforce service-role-only access';
  end if;

  if has_table_privilege('service_role','public.character_reference_attach_receipts','UPDATE')
     or has_table_privilege('service_role','public.character_reference_attach_receipts','DELETE')
     or has_table_privilege('authenticated','public.character_reference_attach_receipts','SELECT') then
    raise exception 'attachment receipt privileges are not append-only/server-only';
  end if;
end;
$attach_test$;

rollback;
