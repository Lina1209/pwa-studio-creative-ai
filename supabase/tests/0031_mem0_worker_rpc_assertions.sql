-- Run after 0029 and 0030 in the same disposable PostgreSQL database.
\i supabase/migrations/20261209000400_mem0_worker_rpc.sql

DO $worker_rpc_assertions$
DECLARE
  u uuid := '12345678-1234-4234-8234-123456789abc';
  n uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
  m0 uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  m2 uuid := 'cccccccc-cccc-4ccc-8ccc-cccccccccccc';
  state_enabled boolean;
  state_version bigint;
  mapped uuid;
  cleared integer;
  claimed jsonb[];
  same_space integer;
  claimed_event_id bigint;
  claimed_token uuid;
  renewed boolean;
BEGIN
  SELECT enabled, consent_version INTO state_enabled, state_version
    FROM public.mem0_get_consent_state(u, 'kati');
  IF state_enabled IS DISTINCT FROM true OR state_version <> 2 THEN
    RAISE EXCEPTION 'consent RPC did not return current opt-in generation';
  END IF;

  PERFORM public.mem0_set_memory_map(u, 'kati', n, m0, 0);
  PERFORM public.mem0_set_memory_map(u, 'kati', n, m2, 2);
  SELECT mem0_memory_id INTO mapped
    FROM private.mem0_memory_map
   WHERE user_id=u AND assistant_id='kati' AND source_note_id=n AND consent_version=2;
  IF mapped <> m2 THEN RAISE EXCEPTION 'generation-scoped mapping was not saved'; END IF;

  SELECT public.mem0_clear_generation_map(u, 'kati', 0) INTO cleared;
  IF cleared <> 1 THEN RAISE EXCEPTION 'old generation mapping was not cleared'; END IF;
  SELECT mem0_memory_id INTO mapped
    FROM private.mem0_memory_map
   WHERE user_id=u AND assistant_id='kati' AND source_note_id=n AND consent_version=2;
  IF mapped <> m2 THEN RAISE EXCEPTION 'clearing old generation erased current mapping'; END IF;

  -- Seed another assistant space. Claims must never overlap the same owner/space,
  -- even when multiple events are queued and multiple worker processes race.
  INSERT INTO private.mem0_sync_outbox(user_id,assistant_id,event_type,payload)
  VALUES
    (u,'kati','upsert_note','{"consent_version":2}'::jsonb),
    (u,'kati','upsert_note','{"consent_version":2}'::jsonb),
    ('99999999-9999-4999-8999-999999999999','pixel','sync_namespace','{"consent_version":0}'::jsonb);

  SELECT array_agg(value) INTO claimed
    FROM public.mem0_claim_sync_events(50, 30) value;
  IF claimed IS NULL OR cardinality(claimed) < 1 THEN
    RAISE EXCEPTION 'public worker RPC returned no claim rows';
  END IF;
  SELECT count(*) INTO same_space
    FROM unnest(claimed) item
   WHERE item->>'user_id' = u::text AND item->>'assistant_id' = 'kati';
  IF same_space > 1 THEN
    RAISE EXCEPTION 'worker claimed multiple concurrent events for one assistant space';
  END IF;

  claimed_event_id := (claimed[1]->>'id')::bigint;
  claimed_token := (claimed[1]->>'claim_token')::uuid;
  SELECT public.mem0_renew_sync_event(claimed_event_id, claimed_token, 180) INTO renewed;
  IF renewed IS NOT TRUE THEN RAISE EXCEPTION 'valid worker lease could not be renewed'; END IF;
  SELECT public.mem0_renew_sync_event(claimed_event_id, gen_random_uuid(), 180) INTO renewed;
  IF renewed IS NOT FALSE THEN RAISE EXCEPTION 'stale worker token unexpectedly renewed lease'; END IF;

  IF has_function_privilege('authenticated',
       'public.mem0_renew_sync_event(bigint,uuid,integer)', 'EXECUTE') THEN
    RAISE EXCEPTION 'authenticated role can execute Mem0 lease renewal RPC';
  END IF;
  IF has_function_privilege('authenticated',
       'public.mem0_claim_sync_events(integer,integer)', 'EXECUTE') THEN
    RAISE EXCEPTION 'authenticated role can execute public Mem0 worker RPC';
  END IF;
  IF NOT has_function_privilege('service_role',
       'public.mem0_claim_sync_events(integer,integer)', 'EXECUTE') THEN
    RAISE EXCEPTION 'service_role cannot execute public Mem0 worker RPC';
  END IF;
END
$worker_rpc_assertions$;
