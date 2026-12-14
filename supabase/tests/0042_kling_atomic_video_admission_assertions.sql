DO $assertions$
DECLARE
  v_definition text;
BEGIN
  v_definition := pg_catalog.pg_get_functiondef(
    'public.admit_kling_video_generation_job(uuid,uuid,uuid,uuid,bigint,text,numeric,jsonb)'::regprocedure
  );
  IF v_definition NOT ILIKE '%reserve_creative_job_financials%'
     OR v_definition NOT ILIKE '%paid_generation_enabled%'
     OR v_definition NOT ILIKE '%provider_enabled%'
     OR v_definition NOT ILIKE '%status=''queued''%'
     OR v_definition NOT ILIKE '%job.admitted%' THEN
    RAISE EXCEPTION 'kling_atomic_admission_contract_incomplete';
  END IF;

  IF NOT has_function_privilege(
       'service_role',
       'public.admit_kling_video_generation_job(uuid,uuid,uuid,uuid,bigint,text,numeric,jsonb)',
       'EXECUTE'
     )
     OR has_function_privilege(
       'authenticated',
       'public.admit_kling_video_generation_job(uuid,uuid,uuid,uuid,bigint,text,numeric,jsonb)',
       'EXECUTE'
     )
     OR has_function_privilege(
       'anon',
       'public.admit_kling_video_generation_job(uuid,uuid,uuid,uuid,bigint,text,numeric,jsonb)',
       'EXECUTE'
     ) THEN
    RAISE EXCEPTION 'kling_atomic_admission_execute_grants_invalid';
  END IF;

  IF NOT (
    SELECT relrowsecurity FROM pg_catalog.pg_class
     WHERE oid='public.video_generation_jobs'::regclass
  ) OR NOT (
    SELECT relrowsecurity FROM pg_catalog.pg_class
     WHERE oid='public.video_generation_job_events'::regclass
  ) THEN
    RAISE EXCEPTION 'video_generation_queue_rls_must_remain_enabled';
  END IF;
END
$assertions$;
