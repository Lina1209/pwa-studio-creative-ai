-- Isolated PostgreSQL assertions for actual-cost text credit settlement.
DO $$
DECLARE
  v_user uuid := '98000000-0000-0000-0000-000000000001';
  v_quote uuid := '98000000-0000-0000-0000-000000000002';
  v_key uuid := '98000000-0000-0000-0000-000000000003';
  v_lot public.credit_lots%rowtype;
  v_res public.credit_reservations%rowtype;
  v_spend bigint;
  v_release bigint;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_proc p
    WHERE p.oid='public.settle_studio_credit_reservation_actual(uuid,bigint,text)'::regprocedure
      AND p.prosecdef=true
      AND p.proconfig IS NOT NULL
      AND EXISTS (
        SELECT 1 FROM unnest(p.proconfig) AS setting
        WHERE setting LIKE 'search_path=%'
      )
  ) THEN
    RAISE EXCEPTION 'text_credit_settlement_rpc_security_definer_or_search_path_missing';
  END IF;
  IF has_function_privilege('anon',
       'public.settle_studio_credit_reservation_actual(uuid,bigint,text)','EXECUTE')
     OR has_function_privilege('authenticated',
       'public.settle_studio_credit_reservation_actual(uuid,bigint,text)','EXECUTE')
     OR NOT has_function_privilege('service_role',
       'public.settle_studio_credit_reservation_actual(uuid,bigint,text)','EXECUTE') THEN
    RAISE EXCEPTION 'text_credit_settlement_rpc_grants_invalid';
  END IF;
  INSERT INTO auth.users(id) VALUES (v_user) ON CONFLICT DO NOTHING;
  PERFORM * FROM public.grant_studio_credits(
    v_user,'admin_adjustment',10,NULL,'text-settle-test-source-001',
    v_user,'text-settle-test-grant-001'
  );
  PERFORM * FROM public.reserve_studio_credits(
    v_user,v_quote,v_key,5,'usd-cent-v1','text_generation',
    '{"provider":"deepseek","model":"deepseek-flash"}'::jsonb
  );
  SELECT * INTO v_res FROM public.settle_studio_credit_reservation_actual(
    v_quote,2,'ci_actual_token_cost'
  );
  IF v_res.status <> 'settled' OR v_res.settled_credits <> 2 THEN
    RAISE EXCEPTION 'text_credit_settlement_status_or_amount_invalid';
  END IF;
  SELECT * INTO v_lot FROM public.credit_lots
   WHERE user_id=v_user AND source_ref='text-settle-test-source-001';
  IF v_lot.remaining_credits <> 8 OR v_lot.reserved_credits <> 0 THEN
    RAISE EXCEPTION 'text_credit_partial_allocation_not_released';
  END IF;
  SELECT coalesce(sum(-amount_credits),0) INTO v_spend
    FROM public.credit_ledger
   WHERE reservation_id=v_res.id AND entry_type='spend';
  SELECT coalesce(sum(amount_credits),0) INTO v_release
    FROM public.credit_ledger
   WHERE reservation_id=v_res.id AND entry_type='release';
  IF v_spend <> 2 OR v_release <> 3 THEN
    RAISE EXCEPTION 'text_credit_spend_and_release_ledger_mismatch';
  END IF;

  -- Exact retry is idempotent; a different actual amount must be rejected.
  PERFORM * FROM public.settle_studio_credit_reservation_actual(
    v_quote,2,'ci_actual_token_cost'
  );
  BEGIN
    PERFORM * FROM public.settle_studio_credit_reservation_actual(
      v_quote,3,'conflicting_retry'
    );
    RAISE EXCEPTION 'text_credit_conflicting_retry_was_accepted';
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM='text_credit_conflicting_retry_was_accepted' THEN RAISE; END IF;
    IF SQLERRM <> 'credit_actual_settlement_conflict' THEN RAISE; END IF;
  END;
END $$;
