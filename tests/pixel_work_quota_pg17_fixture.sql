-- Synthetic PG17-only quota extension. Run after pixel_work_identity_pg17_fixture.sql.
-- Reservation totals conservatively count against daily/monthly spend caps.
ALTER TABLE pixel_identity_test.tasks ADD COLUMN IF NOT EXISTS created_at timestamptz NOT NULL DEFAULT now();
ALTER TABLE pixel_identity_test.tasks ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','completed','cancelled'));

CREATE TABLE pixel_identity_test.quota_policy (
  singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
  per_task_cap_micros bigint NOT NULL CHECK (per_task_cap_micros > 0),
  user_daily_task_cap integer NOT NULL CHECK (user_daily_task_cap > 0),
  user_rolling_24h_task_cap integer NOT NULL CHECK (user_rolling_24h_task_cap > 0),
  global_daily_spend_cap_micros bigint NOT NULL CHECK (global_daily_spend_cap_micros > 0),
  global_monthly_spend_cap_micros bigint NOT NULL CHECK (global_monthly_spend_cap_micros > 0),
  global_concurrency_cap integer NOT NULL CHECK (global_concurrency_cap > 0)
);
CREATE TABLE pixel_identity_test.task_pricing (
  task_kind text PRIMARY KEY CHECK (task_kind IN ('research','repository_audit','code_review','document')),
  reserve_micros bigint NOT NULL CHECK (reserve_micros > 0),
  enabled boolean NOT NULL DEFAULT true
);

CREATE OR REPLACE FUNCTION pixel_identity_test.admit_task_with_quotas(
  p_verified_requester_id uuid, p_budget_account_id text, p_task_kind text,
  p_idempotency_key text, p_request_fingerprint text
) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE
  v_account pixel_identity_test.studio_budget_accounts%ROWTYPE;
  v_policy pixel_identity_test.quota_policy%ROWTYPE;
  v_existing pixel_identity_test.tasks%ROWTYPE;
  v_reserve bigint;
  v_task_id uuid;
  v_user_today bigint;
  v_user_rolling bigint;
  v_daily_spend bigint;
  v_monthly_spend bigint;
  v_active bigint;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE = '42501';
  END IF;
  IF p_verified_requester_id IS NULL OR NOT EXISTS (SELECT 1 FROM pixel_identity_test.users WHERE user_id=p_verified_requester_id) THEN
    RAISE EXCEPTION 'verified requester required' USING ERRCODE = '28000';
  END IF;
  IF p_budget_account_id IS DISTINCT FROM 'studio-pixel-operating-account' THEN
    RAISE EXCEPTION 'canonical studio account required' USING ERRCODE = '22023';
  END IF;
  IF p_idempotency_key IS NULL OR length(trim(p_idempotency_key))=0 OR length(p_idempotency_key)>128 OR
     p_request_fingerprint IS NULL OR length(trim(p_request_fingerprint))=0 OR
     p_task_kind IS NULL THEN
    RAISE EXCEPTION 'invalid admission metadata' USING ERRCODE = '22023';
  END IF;

  -- This row lock serializes all studio-wide Pixel admissions and quota accounting.
  SELECT * INTO v_account FROM pixel_identity_test.studio_budget_accounts
   WHERE budget_account_id=p_budget_account_id FOR UPDATE;
  IF NOT FOUND OR NOT v_account.enabled THEN RAISE EXCEPTION 'Pixel account disabled' USING ERRCODE='P0001'; END IF;
  SELECT * INTO v_policy FROM pixel_identity_test.quota_policy WHERE singleton=true;
  IF NOT FOUND THEN RAISE EXCEPTION 'quota policy missing' USING ERRCODE='P0001'; END IF;
  SELECT reserve_micros INTO v_reserve FROM pixel_identity_test.task_pricing WHERE task_kind=p_task_kind AND enabled=true;
  IF v_reserve IS NULL THEN RAISE EXCEPTION 'task pricing unavailable' USING ERRCODE='22023'; END IF;

  SELECT * INTO v_existing FROM pixel_identity_test.tasks
   WHERE requested_by_user_id=p_verified_requester_id AND agent_key='pixel_work' AND idempotency_key=p_idempotency_key;
  IF FOUND THEN
    IF v_existing.request_fingerprint <> p_request_fingerprint THEN RAISE EXCEPTION 'idempotency fingerprint mismatch' USING ERRCODE='23505'; END IF;
    RETURN v_existing.task_id;
  END IF;
  IF v_reserve > LEAST(v_account.per_task_cap_micros,v_policy.per_task_cap_micros) THEN RAISE EXCEPTION 'per-task cap exceeded' USING ERRCODE='P0001'; END IF;

  SELECT count(*) INTO v_user_today FROM pixel_identity_test.tasks
   WHERE requested_by_user_id=p_verified_requester_id AND created_at >= date_trunc('day', now());
  SELECT count(*) INTO v_user_rolling FROM pixel_identity_test.tasks
   WHERE requested_by_user_id=p_verified_requester_id AND created_at >= now()-interval '24 hours';
  SELECT coalesce(sum(reserved_micros),0) INTO v_daily_spend FROM pixel_identity_test.tasks
   WHERE created_at >= date_trunc('day', now());
  SELECT coalesce(sum(reserved_micros),0) INTO v_monthly_spend FROM pixel_identity_test.tasks
   WHERE created_at >= date_trunc('month', now());
  SELECT count(*) INTO v_active FROM pixel_identity_test.tasks WHERE status='active';

  IF v_user_today >= v_policy.user_daily_task_cap THEN RAISE EXCEPTION 'user daily task quota exceeded' USING ERRCODE='P0001'; END IF;
  IF v_user_rolling >= v_policy.user_rolling_24h_task_cap THEN RAISE EXCEPTION 'user rolling 24h task quota exceeded' USING ERRCODE='P0001'; END IF;
  IF v_daily_spend + v_reserve > v_policy.global_daily_spend_cap_micros THEN RAISE EXCEPTION 'global daily spend cap exceeded' USING ERRCODE='P0001'; END IF;
  IF v_monthly_spend + v_reserve > v_policy.global_monthly_spend_cap_micros THEN RAISE EXCEPTION 'global monthly spend cap exceeded' USING ERRCODE='P0001'; END IF;
  IF v_active >= v_policy.global_concurrency_cap THEN RAISE EXCEPTION 'global concurrency cap exceeded' USING ERRCODE='P0001'; END IF;
  IF v_account.available_micros < v_reserve THEN RAISE EXCEPTION 'studio budget exhausted' USING ERRCODE='P0001'; END IF;

  UPDATE pixel_identity_test.studio_budget_accounts SET available_micros=available_micros-v_reserve,
    reserved_micros=reserved_micros+v_reserve WHERE budget_account_id=p_budget_account_id;
  INSERT INTO pixel_identity_test.tasks(requested_by_user_id,budget_account_id,idempotency_key,request_fingerprint,reserved_micros)
   VALUES(p_verified_requester_id,p_budget_account_id,p_idempotency_key,p_request_fingerprint,v_reserve)
   RETURNING task_id INTO v_task_id;
  RETURN v_task_id;
END; $$;

REVOKE ALL ON FUNCTION pixel_identity_test.admit_task_with_quotas(uuid,text,text,text,text) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION pixel_identity_test.admit_task_with_quotas(uuid,text,text,text,text) TO service_role;
GRANT SELECT, INSERT, UPDATE ON pixel_identity_test.quota_policy, pixel_identity_test.task_pricing TO service_role;
