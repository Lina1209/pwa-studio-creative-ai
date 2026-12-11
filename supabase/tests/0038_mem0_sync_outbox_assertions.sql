-- Assertions for 0038/0039; run after the full migration chain in disposable PostgreSQL.
DO $mem0_outbox_assertions$
DECLARE
  u uuid := '93800000-0000-0000-0000-000000000001';
  n uuid := '93800000-0000-0000-0000-000000000002';
  v bigint; old_target bigint; event_row private.mem0_sync_outbox%rowtype;
  settled boolean; failure_status text; event_count integer;
BEGIN
  INSERT INTO auth.users(id) VALUES (u) ON CONFLICT (id) DO NOTHING;
  PERFORM set_config('request.jwt.claim.role','service_role',true);

  INSERT INTO public.assistant_memory_settings(user_id,assistant_id,enabled)
  VALUES (u,'kati',true);
  SELECT mem0_consent_version INTO v FROM public.assistant_memory_settings
   WHERE user_id=u AND assistant_id='kati';
  IF v <> 0 THEN RAISE EXCEPTION 'initial consent generation must be zero'; END IF;

  INSERT INTO public.assistant_memories(id,user_id,assistant_id,category,content)
  VALUES (n,u,'kati','project','Mem0 outbox integration test');
  IF NOT EXISTS (
    SELECT 1 FROM private.mem0_sync_outbox
     WHERE user_id=u AND assistant_id='kati' AND event_type='upsert_note'
       AND source_note_id=n AND (payload->>'consent_version')::bigint=0
  ) THEN RAISE EXCEPTION 'note create did not enqueue generation-zero upsert'; END IF;

  UPDATE public.assistant_memories SET content='Updated Mem0 outbox test' WHERE id=n;
  SELECT count(*) INTO event_count FROM private.mem0_sync_outbox
   WHERE user_id=u AND assistant_id='kati' AND event_type='upsert_note' AND source_note_id=n;
  IF event_count <> 2 THEN RAISE EXCEPTION 'note update did not enqueue a second upsert'; END IF;

  UPDATE public.assistant_memory_settings SET enabled=false
   WHERE user_id=u AND assistant_id='kati';
  SELECT mem0_consent_version INTO v FROM public.assistant_memory_settings
   WHERE user_id=u AND assistant_id='kati';
  IF v <> 1 THEN RAISE EXCEPTION 'opt-out did not advance generation to one'; END IF;
  SELECT (payload->>'target_consent_version')::bigint INTO old_target
    FROM private.mem0_sync_outbox WHERE user_id=u AND assistant_id='kati'
      AND event_type='delete_namespace' ORDER BY id DESC LIMIT 1;
  IF old_target <> 0 THEN RAISE EXCEPTION 'opt-out delete must target previous generation'; END IF;

  UPDATE public.assistant_memory_settings SET enabled=true
   WHERE user_id=u AND assistant_id='kati';
  SELECT mem0_consent_version INTO v FROM public.assistant_memory_settings
   WHERE user_id=u AND assistant_id='kati';
  IF v <> 2 THEN RAISE EXCEPTION 're-consent did not advance generation to two'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM private.mem0_sync_outbox WHERE user_id=u AND assistant_id='kati'
      AND event_type='sync_namespace' AND (payload->>'consent_version')::bigint=2
  ) THEN RAISE EXCEPTION 're-consent did not queue a generation-two rebuild'; END IF;

  SELECT * INTO event_row FROM private.claim_mem0_sync_events(1,30) LIMIT 1;
  IF event_row.id IS NULL OR event_row.status <> 'processing'
     OR event_row.attempts <> 1 OR event_row.claim_token IS NULL OR event_row.locked_until IS NULL THEN
    RAISE EXCEPTION 'worker claim did not establish a lease';
  END IF;
  SELECT private.complete_mem0_sync_event(event_row.id,gen_random_uuid()) INTO settled;
  IF settled IS NOT FALSE THEN RAISE EXCEPTION 'stale claim token completed an event'; END IF;
  SELECT private.complete_mem0_sync_event(event_row.id,event_row.claim_token) INTO settled;
  IF settled IS NOT TRUE THEN RAISE EXCEPTION 'valid claim token failed to complete an event'; END IF;

  SELECT * INTO event_row FROM private.claim_mem0_sync_events(1,30) LIMIT 1;
  IF event_row.id IS NULL THEN RAISE EXCEPTION 'second event could not be claimed'; END IF;
  SELECT private.fail_mem0_sync_event(event_row.id,event_row.claim_token,'test_retry')
    INTO failure_status;
  IF failure_status <> 'retry' THEN RAISE EXCEPTION 'first failure should enter retry'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM private.mem0_sync_outbox WHERE id=event_row.id AND status='retry'
      AND available_at > now() AND claim_token IS NULL AND locked_until IS NULL
      AND last_error_code='test_retry'
  ) THEN RAISE EXCEPTION 'retry backoff was not persisted'; END IF;

  IF has_function_privilege('authenticated','private.claim_mem0_sync_events(integer,integer)','EXECUTE') THEN
    RAISE EXCEPTION 'authenticated role can claim private Mem0 events';
  END IF;
  IF NOT has_function_privilege('service_role','private.claim_mem0_sync_events(integer,integer)','EXECUTE') THEN
    RAISE EXCEPTION 'service_role cannot claim private Mem0 events';
  END IF;
END
$mem0_outbox_assertions$;
