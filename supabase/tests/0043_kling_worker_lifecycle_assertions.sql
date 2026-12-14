DO $assertions$
DECLARE
  v_name text;
  v_sig text;
  v_definition text;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.columns
     WHERE table_schema='public' AND table_name='media_assets'
       AND column_name='generation_job_id'
  ) THEN
    RAISE EXCEPTION 'media_assets_generation_job_link_column_missing';
  END IF;

  FOR v_name,v_sig IN
    SELECT * FROM (VALUES
      ('receipt','public.record_kling_video_provider_receipt(uuid,text,uuid,text,text)'),
      ('defer','public.defer_kling_video_generation_job(uuid,text,uuid,integer)'),
      ('complete','public.complete_kling_video_generation_job(uuid,text,uuid,uuid)'),
      ('uncertain','public.mark_kling_video_generation_uncertain(uuid,text,uuid,text)')
    ) AS expected(name,signature)
  LOOP
    v_definition := pg_catalog.pg_get_functiondef(v_sig::regprocedure);
    IF v_definition NOT ILIKE '%lease_token%'
       OR v_definition NOT ILIKE '%video_generation_job_events%' THEN
      RAISE EXCEPTION 'kling_worker_lifecycle_contract_incomplete: %',v_name;
    END IF;
    IF NOT has_function_privilege('service_role',v_sig,'EXECUTE')
       OR has_function_privilege('authenticated',v_sig,'EXECUTE')
       OR has_function_privilege('anon',v_sig,'EXECUTE') THEN
      RAISE EXCEPTION 'kling_worker_rpc_grants_invalid: %',v_name;
    END IF;
  END LOOP;

  v_definition := pg_catalog.pg_get_functiondef(
    'public.defer_kling_video_generation_job(uuid,text,uuid,integer)'::regprocedure
  );
  IF v_definition NOT ILIKE '%worker_attempts%' OR v_definition NOT ILIKE '%greatest%' THEN
    RAISE EXCEPTION 'kling_polling_must_not_exhaust_submission_attempts';
  END IF;

  v_definition := pg_catalog.pg_get_functiondef(
    'public.complete_kling_video_generation_job(uuid,text,uuid,uuid)'::regprocedure
  );
  IF v_definition NOT ILIKE '%finish_creative_job_financials%'
     OR v_definition NOT ILIKE '%media_assets%'
     OR v_definition NOT ILIKE '%cost_basis%' THEN
    RAISE EXCEPTION 'kling_completion_must_store_asset_and_settle_finance';
  END IF;
END
$assertions$;
