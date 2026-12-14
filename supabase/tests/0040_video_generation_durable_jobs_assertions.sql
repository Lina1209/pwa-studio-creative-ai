-- Isolated PostgreSQL assertions for durable video jobs and fenced queue leases.
DO $video_job_assertions$
DECLARE
  v_owner uuid := '97000000-0000-4000-8000-000000000001';
  v_key uuid := '97000000-0000-4000-8000-000000000002';
  v_job uuid;
  v_job2 uuid;
  v_replay uuid;
  v_outcome text;
  v_claim record;
  v_claim2 record;
  v_recovered integer;
  v_old_lease uuid;
  v_events integer;
BEGIN
  INSERT INTO auth.users(id) VALUES (v_owner) ON CONFLICT DO NOTHING;

  IF NOT has_table_privilege('authenticated','public.video_generation_jobs','SELECT')
     OR has_table_privilege('authenticated','public.video_generation_jobs','INSERT')
     OR has_table_privilege('authenticated','public.video_generation_jobs','UPDATE')
     OR has_table_privilege('anon','public.video_generation_jobs','SELECT')
     OR has_table_privilege('authenticated','public.video_generation_job_events','INSERT')
     OR has_table_privilege('anon','public.video_generation_job_events','SELECT')
     OR NOT has_function_privilege('service_role',
       'public.create_video_generation_job(uuid,uuid,jsonb)','EXECUTE')
     OR has_function_privilege('authenticated',
       'public.create_video_generation_job(uuid,uuid,jsonb)','EXECUTE')
     OR NOT has_function_privilege('service_role',
       'public.claim_video_generation_jobs(text,integer,integer)','EXECUTE')
     OR NOT has_function_privilege('service_role',
       'public.finish_video_generation_job(uuid,text,uuid,text,text,text)','EXECUTE')
     OR NOT has_function_privilege('service_role',
       'public.requeue_expired_video_generation_jobs(integer)','EXECUTE') THEN
    RAISE EXCEPTION 'video_generation_job_privileges_invalid';
  END IF;

  SELECT outcome,job_id INTO v_outcome,v_job
    FROM public.create_video_generation_job(
      v_owner,v_key,'{"prompt":"Phoenix flight","duration_seconds":10}'::jsonb
    );
  IF v_outcome <> 'created' THEN
    RAISE EXCEPTION 'video_job_initial_create_failed';
  END IF;

  SELECT outcome,job_id INTO v_outcome,v_replay
    FROM public.create_video_generation_job(
      v_owner,v_key,'{"prompt":"Phoenix flight","duration_seconds":10}'::jsonb
    );
  IF v_outcome <> 'already_created' OR v_replay <> v_job THEN
    RAISE EXCEPTION 'video_job_idempotent_replay_failed';
  END IF;

  BEGIN
    PERFORM * FROM public.create_video_generation_job(
      v_owner,v_key,'{"prompt":"different prompt"}'::jsonb
    );
    RAISE EXCEPTION 'video_job_idempotency_conflict_was_accepted';
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM='video_job_idempotency_conflict_was_accepted' THEN RAISE; END IF;
    IF SQLERRM <> 'video_generation_idempotency_conflict' THEN RAISE; END IF;
  END;

  SELECT count(*) INTO v_events FROM public.video_generation_job_events WHERE job_id=v_job;
  IF v_events <> 1 THEN RAISE EXCEPTION 'video_job_create_event_missing_or_duplicated'; END IF;

  IF EXISTS (SELECT 1 FROM public.claim_video_generation_jobs('ci-video-worker',1,30)) THEN
    RAISE EXCEPTION 'prepared_video_job_must_not_be_claimable';
  END IF;

  UPDATE public.video_generation_jobs SET status='queued' WHERE id=v_job;
  SELECT * INTO v_claim FROM public.claim_video_generation_jobs('ci-video-worker',1,30);
  IF v_claim.job_id <> v_job OR v_claim.worker_attempts <> 1
     OR v_claim.lease_token IS NULL THEN
    RAISE EXCEPTION 'video_job_queue_claim_failed';
  END IF;

  BEGIN
    PERFORM public.finish_video_generation_job(
      v_job,'wrong-worker','97000000-0000-4000-8000-000000000099','succeeded',null,null
    );
    RAISE EXCEPTION 'stale_video_job_lease_was_accepted';
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM='stale_video_job_lease_was_accepted' THEN RAISE; END IF;
    IF SQLERRM <> 'stale_video_generation_job_lease' THEN RAISE; END IF;
  END;

  PERFORM public.finish_video_generation_job(
    v_job,'ci-video-worker',v_claim.lease_token,'succeeded',null,null
  );
  IF (SELECT status FROM public.video_generation_jobs WHERE id=v_job) <> 'succeeded' THEN
    RAISE EXCEPTION 'video_job_terminal_status_not_saved';
  END IF;

  BEGIN
    UPDATE public.video_generation_job_events SET event_type='tampered'
     WHERE job_id=v_job;
    RAISE EXCEPTION 'video_job_event_mutation_was_accepted';
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM='video_job_event_mutation_was_accepted' THEN RAISE; END IF;
    IF SQLERRM <> 'video_generation_job_events_are_append_only' THEN RAISE; END IF;
  END;

  SELECT count(*) INTO v_events FROM public.video_generation_job_events WHERE job_id=v_job;
  IF v_events <> 3 THEN RAISE EXCEPTION 'video_job_event_history_incomplete: %',v_events; END IF;

  BEGIN
    DELETE FROM public.video_generation_job_events WHERE job_id=v_job;
    RAISE EXCEPTION 'video_job_event_delete_was_accepted';
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM='video_job_event_delete_was_accepted' THEN RAISE; END IF;
    IF SQLERRM <> 'video_generation_job_events_are_append_only' THEN RAISE; END IF;
  END;

  SELECT job_id INTO v_job2
    FROM public.create_video_generation_job(
      v_owner,'97000000-0000-4000-8000-000000000003',
      '{"prompt":"Recovery lease test"}'::jsonb
    );
  UPDATE public.video_generation_jobs SET status='queued' WHERE id=v_job2;
  SELECT * INTO v_claim2 FROM public.claim_video_generation_jobs('ci-video-worker',1,30);
  IF v_claim2.job_id <> v_job2 THEN
    RAISE EXCEPTION 'video_job_second_claim_failed';
  END IF;
  v_old_lease := v_claim2.lease_token;
  UPDATE public.video_generation_jobs
     SET lease_expires_at=now()-interval '1 second'
   WHERE id=v_job2;
  SELECT public.requeue_expired_video_generation_jobs(10) INTO v_recovered;
  IF v_recovered <> 1
     OR (SELECT status FROM public.video_generation_jobs WHERE id=v_job2) <> 'queued'
     OR (SELECT lease_token FROM public.video_generation_jobs WHERE id=v_job2) IS NOT NULL THEN
    RAISE EXCEPTION 'expired_video_job_lease_recovery_failed';
  END IF;
  SELECT * INTO v_claim2 FROM public.claim_video_generation_jobs('ci-video-worker-retry',1,30);
  IF v_claim2.job_id <> v_job2 OR v_claim2.worker_attempts <> 2 THEN
    RAISE EXCEPTION 'video_job_retry_claim_failed';
  END IF;
  BEGIN
    PERFORM public.finish_video_generation_job(
      v_job2,'ci-video-worker',v_old_lease,'succeeded',null,null
    );
    RAISE EXCEPTION 'stale_video_job_worker_token_was_accepted';
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM='stale_video_job_worker_token_was_accepted' THEN RAISE; END IF;
    IF SQLERRM <> 'stale_video_generation_job_lease' THEN RAISE; END IF;
  END;
  PERFORM public.finish_video_generation_job(
    v_job2,'ci-video-worker-retry',v_claim2.lease_token,'uncertain','provider_timeout','Provider outcome needs reconciliation'
  );
  IF (SELECT status FROM public.video_generation_jobs WHERE id=v_job2) <> 'uncertain' THEN
    RAISE EXCEPTION 'video_job_uncertain_outcome_not_persisted';
  END IF;
END;
$video_job_assertions$;
