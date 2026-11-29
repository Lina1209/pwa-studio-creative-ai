-- PWA Studio: atomic server-side attachment of one verified character reference.
-- FEATURE-BRANCH DRAFT ONLY. Apply only to disposable CI PostgreSQL.
-- Never apply to live Supabase or production without separate approval.
--
-- This transaction appends one v2 slot, changes staged -> attached, increments
-- the character version once, and stores an idempotency receipt atomically.
-- It does not replace/remove an existing slot and does not enqueue cleanup.

begin;

-- Receipts are append-only from the service boundary. Browser roles have no
-- privileges; service_role may read/insert but cannot rewrite committed proof.
revoke update, delete on public.character_reference_attach_receipts from public, anon, authenticated, service_role;
grant select, insert on public.character_reference_attach_receipts to service_role;

create or replace function public.pwa_attach_character_reference_v1(
  p_owner_id uuid,
  p_character_id uuid,
  p_expected_character_version bigint,
  p_slot_id text,
  p_asset_local_reference_id text,
  p_operation_id uuid,
  p_expected_sha256 text,
  p_expected_size_bytes bigint,
  p_expected_file_type text,
  p_display_name text
) returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_character public.characters%rowtype;
  v_receipt public.character_reference_attach_receipts%rowtype;
  v_asset public.media_assets%rowtype;
  v_lock record;
  v_manifest jsonb;
  v_new_manifest jsonb;
  v_reference jsonb;
  v_request jsonb;
  v_request_sha256 text;
  v_response jsonb;
  v_slot text;
  v_asset_local text;
  v_slots text[] := array[]::text[];
  v_asset_ids text[] := array[]::text[];
  v_all_asset_ids text[];
  v_new_asset_id uuid;
  v_receipt_id uuid := gen_random_uuid();
  v_display_name text;
  v_locked_count integer := 0;
  v_existing_count integer := 0;
  v_attached_count integer := 0;
  v_distinct_key_count integer := 0;
begin
  v_display_name := btrim(coalesce(p_display_name,''));

  if p_owner_id is null or p_character_id is null or p_operation_id is null
     or p_expected_character_version is null or p_expected_character_version < 1
     or p_slot_id is null
     or p_slot_id !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}(-[a-z0-9_-]{8,80})?$'
     or p_asset_local_reference_id is null
     or p_asset_local_reference_id !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}(-[a-z0-9_-]{8,80})?$'
     or p_expected_sha256 is null or p_expected_sha256 !~ '^[0-9a-f]{64}$'
     or p_expected_size_bytes is null or p_expected_size_bytes not between 1 and 8388608
     or p_expected_file_type is null or p_expected_file_type not in ('image/png','image/jpeg','image/webp')
     or length(v_display_name) not between 1 and 120
     or v_display_name ~ '[[:cntrl:]]' then
    raise exception 'invalid character reference attachment request' using errcode='22023';
  end if;

  v_request := jsonb_build_object(
    'owner_id',p_owner_id,
    'character_id',p_character_id,
    'expected_character_version',p_expected_character_version,
    'slot_id',p_slot_id,
    'asset_local_reference_id',p_asset_local_reference_id,
    'operation_id',p_operation_id,
    'sha256',p_expected_sha256,
    'size_bytes',p_expected_size_bytes,
    'file_type',p_expected_file_type,
    'display_name',v_display_name
  );
  v_request_sha256 := encode(digest(convert_to(v_request::text,'UTF8'),'sha256'),'hex');

  -- Global row-lock order: character first, then all relevant media rows by ID.
  -- This matches whole-character cleanup and upload verification's character
  -- fencing, and serializes versioned passport edits with attachment.
  select * into v_character
  from public.characters
  where id=p_character_id and owner_id=p_owner_id
  for update;
  if not found then
    return jsonb_build_object('not_found',true);
  end if;

  -- Check receipt after the character lock so same-character retries serialize.
  -- A committed retry remains replayable even if cleanup was requested later.
  select * into v_receipt
  from public.character_reference_attach_receipts
  where owner_id=p_owner_id and operation_id=p_operation_id
  for update;
  if found then
    if v_receipt.request_sha256 is distinct from v_request_sha256
       or v_receipt.character_id is distinct from p_character_id then
      raise exception 'attachment operation ID was reused with different input'
        using errcode='23505';
    end if;
    return v_receipt.response;
  end if;

  if v_character.cleanup_operation_id is not null then
    raise exception 'character cleanup is already in progress' using errcode='23514';
  end if;

  if v_character.version <> p_expected_character_version then
    return jsonb_build_object('conflict',true,'version',v_character.version);
  end if;

  if jsonb_typeof(v_character.reference_data) is distinct from 'object' then
    raise exception 'character reference passport is malformed' using errcode='23514';
  end if;

  v_manifest := coalesce(v_character.reference_data->'referenceImages','[]'::jsonb);
  if jsonb_typeof(v_manifest) is distinct from 'array' then
    raise exception 'character reference manifest is invalid' using errcode='23514';
  end if;
  if jsonb_array_length(v_manifest) > 5 then
    raise exception 'character reference manifest is full' using errcode='23514';
  end if;

  -- Preserve existing legacy and v2 entries exactly; only derive their stable
  -- slot/asset identities for validation and lock acquisition.
  for v_reference in
    select value from jsonb_array_elements(v_manifest) as entries(value)
  loop
    if jsonb_typeof(v_reference) is distinct from 'object' then
      raise exception 'character reference descriptor is invalid' using errcode='23514';
    end if;

    if v_reference ? 'slot_id' or v_reference ? 'asset_local_reference_id' then
      if v_reference ? 'id'
         or jsonb_typeof(v_reference->'slot_id') is distinct from 'string'
         or jsonb_typeof(v_reference->'asset_local_reference_id') is distinct from 'string' then
        raise exception 'character v2 reference identity is invalid' using errcode='23514';
      end if;
      v_slot := v_reference->>'slot_id';
      v_asset_local := v_reference->>'asset_local_reference_id';
    else
      if jsonb_typeof(v_reference->'id') is distinct from 'string' then
        raise exception 'legacy character reference identity is invalid' using errcode='23514';
      end if;
      v_slot := v_reference->>'id';
      v_asset_local := v_slot;
    end if;

    if v_slot !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}(-[a-z0-9_-]{8,80})?$'
       or v_asset_local !~ '^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}(-[a-z0-9_-]{8,80})?$' then
      raise exception 'character reference identity is malformed' using errcode='23514';
    end if;
    if v_slot = any(v_slots) or v_asset_local = any(v_asset_ids) then
      raise exception 'character reference manifest contains duplicate identities' using errcode='23505';
    end if;
    if v_slot = p_slot_id or v_asset_local = p_asset_local_reference_id then
      raise exception 'reference slot or asset identity already exists' using errcode='23505';
    end if;

    v_slots := array_append(v_slots,v_slot);
    v_asset_ids := array_append(v_asset_ids,v_asset_local);
  end loop;

  -- Every existing passport entry must already have one exact ready/attached
  -- asset. Quarantined legacy rows are not silently promoted by this operation.
  select count(*) into v_existing_count
  from public.media_assets a
  where a.owner_id=p_owner_id and a.character_id=p_character_id
    and a.local_reference_id = any(v_asset_ids);

  select count(*) into v_attached_count
  from public.media_assets a
  where a.owner_id=p_owner_id and a.character_id=p_character_id
    and a.local_reference_id = any(v_asset_ids)
    and a.status='ready' and a.attachment_status='attached';

  if v_existing_count <> cardinality(v_asset_ids)
     or v_attached_count <> cardinality(v_asset_ids) then
    raise exception 'existing passport references require explicit reconciliation before adding another'
      using errcode='23514';
  end if;

  select count(*) into v_attached_count
  from public.media_assets a
  where a.owner_id=p_owner_id and a.character_id=p_character_id
    and a.attachment_status='attached';
  if v_attached_count <> cardinality(v_asset_ids) then
    raise exception 'attached media catalog does not exactly match the passport manifest'
      using errcode='23514';
  end if;

  v_all_asset_ids := array_append(v_asset_ids,p_asset_local_reference_id);

  -- Lock all referenced media rows in deterministic ID order, including the
  -- new staged asset. The unique migration-0025 key makes each identity unique.
  for v_asset in
    select *
    from public.media_assets a
    where a.owner_id=p_owner_id and a.character_id=p_character_id
      and a.local_reference_id = any(v_all_asset_ids)
    order by a.id
    for update
  loop
    v_locked_count := v_locked_count + 1;

    if v_asset.bucket <> 'studio-media'
       or v_asset.status <> 'ready'
       or v_asset.storage_path is null
       or v_asset.storage_path !~ ('^' || p_owner_id::text || '/characters/' || p_character_id::text || '/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.(png|jpg|webp)$')
       or v_asset.content_sha256 is null or v_asset.content_sha256 !~ '^[0-9a-f]{64}$'
       or v_asset.size_bytes is null or v_asset.size_bytes not between 1 and 8388608
       or v_asset.file_type is null
       or v_asset.file_type not in ('image/png','image/jpeg','image/webp') then
      raise exception 'referenced media asset is not a valid verified private image' using errcode='23514';
    end if;

    if v_asset.local_reference_id = p_asset_local_reference_id then
      if v_asset.attachment_status <> 'staged'
         or v_asset.content_sha256 <> p_expected_sha256
         or v_asset.size_bytes <> p_expected_size_bytes
         or v_asset.file_type <> p_expected_file_type then
        raise exception 'staged media asset is not ready or its verified fingerprint does not match'
          using errcode='23514';
      end if;
      v_new_asset_id := v_asset.id;
    else
      if v_asset.attachment_status <> 'attached' then
        raise exception 'existing passport media is not attached' using errcode='23514';
      end if;
    end if;
  end loop;

  if v_locked_count <> cardinality(v_all_asset_ids) or v_new_asset_id is null then
    raise exception 'exact owner-scoped media identity was not found' using errcode='P0002';
  end if;

  select count(distinct (a.bucket,a.storage_path)) into v_distinct_key_count
  from public.media_assets a
  where a.owner_id=p_owner_id and a.character_id=p_character_id
    and a.local_reference_id = any(v_all_asset_ids);
  if v_distinct_key_count <> cardinality(v_all_asset_ids) then
    raise exception 'multiple media identities resolve to the same private object' using errcode='23505';
  end if;

  -- Match the exact-object advisory-lock derivation used by both cleanup
  -- reference triggers. Acquire the full current+new key set globally sorted
  -- before updating the passport; its BEFORE trigger will reacquire these locks.
  for v_lock in
    select distinct a.bucket,a.storage_path
    from public.media_assets a
    where a.owner_id=p_owner_id and a.character_id=p_character_id
      and a.local_reference_id = any(v_all_asset_ids)
    order by a.bucket,a.storage_path
  loop
    perform pg_advisory_xact_lock(hashtextextended(
      p_owner_id::text || ':' || v_lock.bucket || ':' || v_lock.storage_path, 0
    ));
  end loop;

  -- Recheck the immutable staged identity after all relevant object locks.
  if not exists (
    select 1 from public.media_assets a
    where a.id=v_new_asset_id and a.owner_id=p_owner_id
      and a.character_id=p_character_id
      and a.local_reference_id=p_asset_local_reference_id
      and a.status='ready' and a.attachment_status='staged'
      and a.content_sha256=p_expected_sha256
      and a.size_bytes=p_expected_size_bytes
      and a.file_type=p_expected_file_type
  ) then
    raise exception 'staged media identity changed during attachment' using errcode='23514';
  end if;

  v_reference := jsonb_build_object(
    'slot_id',p_slot_id,
    'asset_local_reference_id',p_asset_local_reference_id,
    'name',v_display_name,
    'type',p_expected_file_type
  );
  v_new_manifest := v_manifest || jsonb_build_array(v_reference);

  update public.characters
  set reference_data=jsonb_set(reference_data,'{referenceImages}',v_new_manifest,true),
      version=version+1
  where id=p_character_id and owner_id=p_owner_id
    and version=p_expected_character_version
    and cleanup_operation_id is null
  returning * into v_character;
  if not found then
    return jsonb_build_object('conflict',true,'version',p_expected_character_version);
  end if;

  update public.media_assets
  set attachment_status='attached',
      attached_at=clock_timestamp(),
      version=version+1,
      attachment_operation_id=p_operation_id
  where id=v_new_asset_id and owner_id=p_owner_id
    and character_id=p_character_id and local_reference_id=p_asset_local_reference_id
    and status='ready' and attachment_status='staged';
  if not found then
    raise exception 'staged media asset attachment transition was lost' using errcode='23514';
  end if;

  v_response := jsonb_build_object(
    'character_id',p_character_id,
    'character_version',v_character.version,
    'slot_id',p_slot_id,
    'asset_local_reference_id',p_asset_local_reference_id,
    'asset_id',v_new_asset_id,
    'attachment_status','attached',
    'operation_id',p_operation_id,
    'receipt_id',v_receipt_id
  );

  insert into public.character_reference_attach_receipts(
    id,owner_id,character_id,asset_id,operation_id,request_sha256,
    expected_character_version,resulting_character_version,slot_id,
    local_reference_id,content_sha256,size_bytes,file_type,response
  ) values (
    v_receipt_id,p_owner_id,p_character_id,v_new_asset_id,p_operation_id,
    v_request_sha256,p_expected_character_version,v_character.version,p_slot_id,
    p_asset_local_reference_id,p_expected_sha256,p_expected_size_bytes,
    p_expected_file_type,v_response
  );

  return v_response;
end;
$$;

revoke all on function public.pwa_attach_character_reference_v1(
  uuid,uuid,bigint,text,text,uuid,text,bigint,text,text
) from public, anon, authenticated;
grant execute on function public.pwa_attach_character_reference_v1(
  uuid,uuid,bigint,text,text,uuid,text,bigint,text,text
) to service_role;

comment on function public.pwa_attach_character_reference_v1(
  uuid,uuid,bigint,text,text,uuid,text,bigint,text,text
) is
  'Atomically attaches one ready staged private image to a character passport slot; service_role only; no replacement or deletion.';

commit;
