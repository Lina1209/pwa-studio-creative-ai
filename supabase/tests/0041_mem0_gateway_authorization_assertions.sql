-- Synthetic-only authorization contract for the private Mem0 gateway.
do $$
declare
  v_owner_id uuid := '12345678-1234-4234-8234-123456789abc';
  v_note_id uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
  v_claim uuid := 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  v_event_id bigint;
  result jsonb;
begin
  perform set_config('request.jwt.claim.sub',v_owner_id::text,true);
  perform set_config('request.jwt.claim.role','authenticated',true);
  insert into auth.users(id) values(v_owner_id) on conflict(id) do nothing;
  insert into public.assistant_memory_settings(user_id,assistant_id,enabled,mem0_consent_version)
  values(v_owner_id,'kati',true,7)
  on conflict(user_id,assistant_id) do update
    set enabled=true,mem0_consent_version=7;

  insert into public.assistant_memories(id,user_id,assistant_id,category,content)
  values(v_note_id,v_owner_id,'kati','project','synthetic canonical note');

  insert into private.mem0_sync_outbox(
    user_id,assistant_id,event_type,source_note_id,payload,status,claim_token,locked_until
  ) values(
    v_owner_id,'kati','upsert_note',v_note_id,
    jsonb_build_object('consent_version',7),
    'processing',v_claim,now()+interval '5 minutes'
  ) returning id into v_event_id;

  result := public.mem0_gateway_authorize_event(
    v_event_id,v_claim,v_owner_id,'kati','upsert',v_note_id,7,null
  );
  if result->>'authorized' <> 'true'
     or result->>'note_content' <> 'synthetic canonical note'
     or result->>'category' <> 'project' then
    raise exception 'Gateway authorization did not return the canonical scoped note.';
  end if;

  if (select count(*) from private.mem0_gateway_audit
      where event_id=v_event_id and operation='upsert' and owner_id=v_owner_id) <> 1 then
    raise exception 'Gateway authorization audit event is missing.';
  end if;

  update public.assistant_memory_settings
     set enabled=false, mem0_consent_version=8
   where user_id=v_owner_id and assistant_id='kati';
  result := public.mem0_gateway_authorize_event(
    v_event_id,v_claim,v_owner_id,'kati','upsert',v_note_id,7,null
  );
  if result->>'stale' <> 'true' then
    raise exception 'Stale consent generation was not safely skipped.';
  end if;

  begin
    perform public.mem0_gateway_authorize_event(
      v_event_id,v_claim,'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      'kati','upsert',v_note_id,7,null
    );
    raise exception 'Cross-tenant event authorization unexpectedly succeeded.';
  exception when insufficient_privilege then
    null;
  end;


  -- Expired leases and stale claim tokens must be rejected before any audit/mutation.
  insert into private.mem0_sync_outbox(
    user_id,assistant_id,event_type,source_note_id,payload,status,claim_token,locked_until
  ) values(
    v_owner_id,'kati','upsert_note',v_note_id,
    jsonb_build_object('consent_version',8),
    'processing',v_claim,now()-interval '1 second'
  ) returning id into v_event_id;
  begin
    perform public.mem0_gateway_authorize_event(
      v_event_id,v_claim,v_owner_id,'kati','upsert',v_note_id,8,null
    );
    raise exception 'Expired Mem0 queue lease unexpectedly authorized.';
  exception when insufficient_privilege then
    null;
  end;

  update private.mem0_sync_outbox set locked_until=now()+interval '5 minutes'
   where id=v_event_id;
  begin
    perform public.mem0_gateway_authorize_event(
      v_event_id,gen_random_uuid(),v_owner_id,'kati','upsert',v_note_id,8,null
    );
    raise exception 'Stale Mem0 claim token unexpectedly authorized.';
  exception when insufficient_privilege then
    null;
  end;

  begin
    perform public.mem0_gateway_authorize_event(
      v_event_id,v_claim,v_owner_id,'pixel','upsert',v_note_id,8,null
    );
    raise exception 'Cross-assistant Mem0 event unexpectedly authorized.';
  exception when insufficient_privilege then
    null;
  end;

  begin
    perform public.mem0_gateway_authorize_event(
      v_event_id,v_claim,v_owner_id,'kati','delete_note',v_note_id,8,null
    );
    raise exception 'Mismatched event operation unexpectedly authorized.';
  exception when insufficient_privilege then
    null;
  end;

  if has_function_privilege('authenticated',
      'public.mem0_gateway_authorize_event(bigint,uuid,uuid,text,text,uuid,bigint,bigint)',
      'EXECUTE') then
    raise exception 'Authenticated role can execute the gateway authorization RPC.';
  end if;
end $$;
