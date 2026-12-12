-- Worker RPC contract: run after the complete migration chain including 0038/0039.
DO $worker_rpc_assertions$
DECLARE
  u uuid := '93900000-0000-0000-0000-000000000001';
  u2 uuid := '93900000-0000-0000-0000-000000000011';
  n uuid := '93900000-0000-0000-0000-000000000002';
  m0 uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  m2 uuid := 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  mapped uuid; cleared integer; claimed jsonb; event_id bigint; token uuid; renewed boolean;
  recovered jsonb; old_token uuid; recovered_id bigint;
BEGIN
  INSERT INTO auth.users(id) VALUES(u) ON CONFLICT DO NOTHING;
  INSERT INTO public.assistant_memory_settings(user_id,assistant_id,enabled)
  VALUES(u,'kati',true) ON CONFLICT(user_id,assistant_id) DO UPDATE SET enabled=true;
  PERFORM public.mem0_set_memory_map(u,'kati',n,m0,0);
  PERFORM public.mem0_set_memory_map(u,'kati',n,m2,2);
  SELECT mem0_memory_id INTO mapped FROM private.mem0_memory_map
   WHERE user_id=u AND assistant_id='kati' AND source_note_id=n AND consent_version=2;
  IF mapped IS DISTINCT FROM m2 THEN RAISE EXCEPTION 'generation scoped map failed'; END IF;
  SELECT public.mem0_clear_generation_map(u,'kati',0) INTO cleared;
  IF cleared <> 1 THEN RAISE EXCEPTION 'old generation map clear failed'; END IF;
  SELECT mem0_memory_id INTO mapped FROM private.mem0_memory_map
   WHERE user_id=u AND assistant_id='kati' AND source_note_id=n AND consent_version=2;
  IF mapped IS DISTINCT FROM m2 THEN RAISE EXCEPTION 'old clear erased current map'; END IF;

  INSERT INTO private.mem0_sync_outbox(user_id,assistant_id,event_type,payload)
  VALUES(u,'kati','upsert_note','{"consent_version":2}'::jsonb);
  SELECT value INTO claimed FROM public.mem0_claim_sync_events(10,30) value LIMIT 1;
  IF claimed IS NULL OR claimed->>'status' <> 'processing' THEN
    RAISE EXCEPTION 'worker claim did not return leased event';
  END IF;
  event_id := (claimed->>'id')::bigint; token := (claimed->>'claim_token')::uuid;
  SELECT public.mem0_renew_sync_event(event_id,token,180) INTO renewed;
  IF renewed IS NOT TRUE THEN RAISE EXCEPTION 'valid lease renewal failed'; END IF;
  SELECT public.mem0_renew_sync_event(event_id,gen_random_uuid(),180) INTO renewed;
  IF renewed IS NOT FALSE THEN RAISE EXCEPTION 'stale lease token renewed'; END IF;


  -- Simulate a gateway process dying after claim: an expired lease must be
  -- reclaimed with a new fencing token; the abandoned process cannot settle it.
  INSERT INTO auth.users(id) VALUES(u2) ON CONFLICT DO NOTHING;
  INSERT INTO private.mem0_sync_outbox(
    user_id,assistant_id,event_type,payload,status,attempts,claim_token,locked_until
  ) VALUES(
    u2,'pixel','sync_namespace','{"consent_version":0}'::jsonb,
    'processing',1,gen_random_uuid(),now()-interval '1 second'
  ) RETURNING id,claim_token INTO recovered_id,old_token;
  SELECT value INTO recovered FROM public.mem0_claim_sync_events(1,30) value
   WHERE value->>'id'=recovered_id::text LIMIT 1;
  IF recovered IS NULL OR recovered->>'status'<>'processing'
     OR (recovered->>'attempts')::integer<>2
     OR (recovered->>'claim_token')::uuid=old_token THEN
    RAISE EXCEPTION 'expired processing lease was not safely reclaimed with a new token';
  END IF;
  IF public.mem0_complete_sync_event(recovered_id,old_token) IS NOT FALSE THEN
    RAISE EXCEPTION 'abandoned gateway process settled a reclaimed event';
  END IF;
  IF public.mem0_complete_sync_event(recovered_id,(recovered->>'claim_token')::uuid) IS NOT TRUE THEN
    RAISE EXCEPTION 'reclaimed event could not be settled by the new lease owner';
  END IF;

  IF has_function_privilege('authenticated','public.mem0_claim_sync_events(integer,integer)','EXECUTE') THEN
    RAISE EXCEPTION 'authenticated role can claim private worker jobs';
  END IF;
  IF NOT has_function_privilege('service_role','public.mem0_claim_sync_events(integer,integer)','EXECUTE') THEN
    RAISE EXCEPTION 'service_role cannot claim worker jobs';
  END IF;
END
$worker_rpc_assertions$;
