DO $assertions$
DECLARE
  v_switch boolean;
  v_budget_enabled boolean;
  v_daily numeric;
  v_monthly numeric;
  v_definition text;
  v_constraint_count integer;
BEGIN
  SELECT provider_enabled->>'kling' = 'true'
    INTO v_switch
    FROM public.studio_financial_controls
   WHERE id = true;
  IF v_switch IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'kling_financial_switch_must_default_to_false';
  END IF;

  SELECT enabled, daily_limit_usd, monthly_limit_usd
    INTO v_budget_enabled, v_daily, v_monthly
    FROM public.studio_provider_budgets
   WHERE provider = 'kling';
  IF NOT FOUND OR v_budget_enabled IS DISTINCT FROM false
     OR v_daily <= 0 OR v_monthly < v_daily THEN
    RAISE EXCEPTION 'kling_provider_budget_must_exist_disabled';
  END IF;

  SELECT count(*) INTO v_constraint_count
    FROM pg_catalog.pg_constraint
   WHERE conrelid IN (
     'public.studio_provider_budgets'::regclass,
     'public.studio_spend_reservations'::regclass,
     'public.creative_job_financial_links'::regclass,
     'public.studio_provider_budget_events'::regclass
   )
     AND contype = 'c'
     AND pg_catalog.pg_get_constraintdef(oid) ILIKE '%kling%';
  IF v_constraint_count <> 4 THEN
    RAISE EXCEPTION 'kling_provider_constraints_incomplete';
  END IF;

  v_definition := pg_catalog.pg_get_functiondef(
    'public.set_studio_financial_controls(uuid,boolean,jsonb)'::regprocedure
  );
  IF v_definition NOT ILIKE '%kling%' THEN
    RAISE EXCEPTION 'kling_financial_control_rpc_allowlist_missing';
  END IF;

  v_definition := pg_catalog.pg_get_functiondef(
    'public.reserve_studio_provider_spend(text,uuid,uuid,numeric)'::regprocedure
  );
  IF v_definition NOT ILIKE '%kling%' THEN
    RAISE EXCEPTION 'kling_provider_reservation_rpc_allowlist_missing';
  END IF;

  v_definition := pg_catalog.pg_get_functiondef(
    'public.update_studio_provider_budget(text,numeric,numeric,boolean,uuid)'::regprocedure
  );
  IF v_definition NOT ILIKE '%kling%' THEN
    RAISE EXCEPTION 'kling_provider_budget_rpc_allowlist_missing';
  END IF;

  v_definition := pg_catalog.pg_get_functiondef(
    'public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)'::regprocedure
  );
  IF v_definition NOT ILIKE '%kling%' THEN
    RAISE EXCEPTION 'kling_creative_job_finance_rpc_allowlist_missing';
  END IF;

  IF NOT (
    SELECT relrowsecurity FROM pg_catalog.pg_class
     WHERE oid = 'public.studio_provider_budgets'::regclass
  ) OR NOT (
    SELECT relrowsecurity FROM pg_catalog.pg_class
     WHERE oid = 'public.studio_spend_reservations'::regclass
  ) OR NOT (
    SELECT relrowsecurity FROM pg_catalog.pg_class
     WHERE oid = 'public.creative_job_financial_links'::regclass
  ) THEN
    RAISE EXCEPTION 'kling_finance_tables_must_keep_rls_enabled';
  END IF;
END
$assertions$;
