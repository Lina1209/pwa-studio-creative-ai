-- Synthetic assertion: note text and category are never duplicated into outbox payloads.
do $$
declare
  v_owner uuid := '12345678-1234-4234-8234-123456789abc';
  v_note uuid := 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  v_payload jsonb;
  v_definition text;
begin
  perform set_config('request.jwt.claim.sub',v_owner::text,true);
  perform set_config('request.jwt.claim.role','authenticated',true);
  insert into auth.users(id) values(v_owner) on conflict(id) do nothing;
  insert into public.assistant_memory_settings(user_id,assistant_id,enabled)
  values(v_owner,'pixel',true)
  on conflict(user_id,assistant_id) do update set enabled=true;
  insert into public.assistant_memories(id,user_id,assistant_id,category,content)
  values(v_note,v_owner,'pixel','private-category','synthetic private note');
  select payload into v_payload from private.mem0_sync_outbox
   where user_id=v_owner and assistant_id='pixel' and event_type='upsert_note'
     and source_note_id=v_note order by id desc limit 1;
  if v_payload is null or v_payload ? 'content' or v_payload ? 'category'
     or v_payload->>'consent_version' is null then
    raise exception 'mem0_outbox_payload_must_contain_only_consent_generation';
  end if;
  select pg_get_functiondef('private.enqueue_mem0_note_change()'::regprocedure) into v_definition;
  if position('new.content' in lower(v_definition))>0 or position('old.content' in lower(v_definition))>0 then
    raise exception 'mem0_outbox_trigger_must_not_read_note_text';
  end if;
end $$;
