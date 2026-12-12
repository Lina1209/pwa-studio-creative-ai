-- Synthetic-only authorization contract for the private Mem0 gateway.
do $$
declare
  owner_id uuid := '12345678-1234-4234-8234-123456789abc';
  note_id uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
  claim uuid := 'dddddddd-dddd-4ddd-8ddd-dddddddddddd';
  event_id bigint;
  result jsonb;
begin
  insert into public.assistant_memory_settings(user_id,assistant_id,enabled,mem0_consent_version)
  values(owner_id,'kati',true,7)
  on conflict(user_id,assistant_id) do update
    set enabled=true,mem0_consent_version=7;

  insert into public.assistant_memories(id,user_id,assistant_id,category,content)
  values(note_id,owner_id,'kati','project','synthetic canonical note');

  insert into private.mem0_sync_outbox(
    user_id,assistant_id,event_type,source_note_id,payload,status,claim_token,locked_until
  ) values(
    owner_id,'kati','upsert_note',note_id,
    jsonb_build_object('consent_version',7),
    'processing',claim,now()+interval '5 minutes'
  ) returning id into event_id;

  result := public.mem0_gateway_authorize_event(
    event_id,claim,owner_id,'kati','upsert',note_id,7,null
  );
  if result->>'authorized' <> 'true'
     or result->>'note_content' <> 'synthetic canonical note'
     or result->>'category' <> 'project' then
    raise exception 'Gateway authorization did not return the canonical scoped note.';
  end if;

  if (select count(*) from private.mem0_gateway_audit
      where event_id=event_id and operation='upsert' and owner_id=owner_id) <> 1 then
    raise exception 'Gateway authorization audit event is missing.';
  end if;

  begin
    perform public.mem0_gateway_authorize_event(
      event_id,claim,'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
      'kati','upsert',note_id,7,null
    );
    raise exception 'Cross-tenant event authorization unexpectedly succeeded.';
  exception when insufficient_privilege then
    null;
  end;

  if has_function_privilege('authenticated',
      'public.mem0_gateway_authorize_event(bigint,uuid,uuid,text,text,uuid,bigint,bigint)',
      'EXECUTE') then
    raise exception 'Authenticated role can execute the gateway authorization RPC.';
  end if;
end $$;
