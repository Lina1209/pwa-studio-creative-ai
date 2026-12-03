-- Synthetic PG17 contract fixture for the backend Pixel Work RPC interface.
-- Run after pixel_work_execution_pg17_fixture.sql and its contract.
-- Never apply this file to Supabase or production.

ALTER TABLE pixel_identity_test.tasks
  ADD COLUMN IF NOT EXISTS task_kind text,
  ADD COLUMN IF NOT EXISTS payload_envelope jsonb;

CREATE TABLE IF NOT EXISTS pixel_identity_test.payload_key_registry (
  key_id text PRIMARY KEY,
  enabled boolean NOT NULL DEFAULT true
);
INSERT INTO pixel_identity_test.payload_key_registry(key_id,enabled)
VALUES ('pixel-v1',true)
ON CONFLICT(key_id) DO UPDATE SET enabled=EXCLUDED.enabled;

CREATE OR REPLACE FUNCTION pixel_identity_test.admit_pixel_work_task(
  p_task_id uuid,
  p_verified_requester_id uuid,
  p_budget_account_id text,
  p_agent_key text,
  p_task_kind text,
  p_idempotency_key text,
  p_request_fingerprint text,
  p_payload_envelope jsonb
) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE
  v_account pixel_identity_test.studio_budget_accounts%ROWTYPE;
  v_policy pixel_identity_test.quota_policy%ROWTYPE;
  v_existing pixel_identity_test.tasks%ROWTYPE;
  v_reserve bigint;
  v_user_today bigint;
  v_user_rolling bigint;
  v_daily_spend bigint;
  v_monthly_spend bigint;
  v_active bigint;
  v_queue_depth bigint;
  v_nonce bytea;
  v_ciphertext bytea;
BEGIN
  IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  IF p_task_id IS NULL OR p_verified_requester_id IS NULL OR NOT EXISTS (
    SELECT 1 FROM pixel_identity_test.users WHERE user_id=p_verified_requester_id
  ) THEN
    RAISE EXCEPTION 'verified requester and task identity required' USING ERRCODE='28000';
  END IF;
  IF p_budget_account_id IS DISTINCT FROM 'studio-pixel-operating-account'
     OR p_agent_key IS DISTINCT FROM 'pixel_work' THEN
    RAISE EXCEPTION 'canonical Pixel studio account and agent required' USING ERRCODE='22023';
  END IF;
  IF p_task_kind NOT IN ('research','repository_audit','code_review','document')
     OR p_idempotency_key IS NULL OR length(trim(p_idempotency_key))=0
     OR length(p_idempotency_key)>128
     OR p_request_fingerprint IS NULL OR p_request_fingerprint !~ '^[0-9a-f]{64}$' THEN
    RAISE EXCEPTION 'invalid Pixel Work admission metadata' USING ERRCODE='22023';
  END IF;
  IF p_payload_envelope IS NULL OR jsonb_typeof(p_payload_envelope)<>'object'
     OR (SELECT count(*) FROM jsonb_object_keys(p_payload_envelope))<>4
     OR NOT (p_payload_envelope ?& ARRAY['version','key_id','nonce','ciphertext'])
     OR p_payload_envelope->'version' IS DISTINCT FROM '1'::jsonb
     OR length(coalesce(p_payload_envelope->>'key_id','')) NOT BETWEEN 1 AND 128
     OR NOT EXISTS (
       SELECT 1 FROM pixel_identity_test.payload_key_registry
       WHERE key_id=p_payload_envelope->>'key_id' AND enabled=true
     ) THEN
    RAISE EXCEPTION 'invalid or unapproved encrypted payload envelope' USING ERRCODE='22023';
  END IF;
  BEGIN
    v_nonce := decode(p_payload_envelope->>'nonce','base64');
    v_ciphertext := decode(p_payload_envelope->>'ciphertext','base64');
  EXCEPTION WHEN OTHERS THEN
    RAISE EXCEPTION 'encrypted payload encoding is invalid' USING ERRCODE='22023';
  END;
  IF octet_length(v_nonce)<>12 OR octet_length(v_ciphertext)<16 THEN
    RAISE EXCEPTION 'encrypted payload is truncated' USING ERRCODE='22023';
  END IF;

  SELECT * INTO v_account FROM pixel_identity_test.studio_budget_accounts
   WHERE budget_account_id=p_budget_account_id FOR UPDATE;
  IF NOT FOUND OR NOT v_account.enabled THEN
    RAISE EXCEPTION 'studio Pixel budget is disabled or missing' USING ERRCODE='P0001';
  END IF;

  SELECT * INTO v_existing FROM pixel_identity_test.tasks
   WHERE requested_by_user_id=p_verified_requester_id
     AND agent_key='pixel_work' AND idempotency_key=p_idempotency_key;
  IF FOUND THEN
    IF v_existing.request_fingerprint<>p_request_fingerprint
       OR v_existing.task_id<>p_task_id THEN
      RETURN jsonb_build_object('outcome','conflict','task_id',v_existing.task_id,
        'status',coalesce(v_existing.execution_state,'queued'));
    END IF;
    RETURN jsonb_build_object('outcome','duplicate','task_id',v_existing.task_id,
      'status',CASE v_existing.execution_state
        WHEN 'executing' THEN 'executing'
        WHEN 'completed' THEN 'completed'
        WHEN 'cancelled' THEN 'cancelled'
        WHEN 'provider_unknown' THEN 'provider_unknown'
        ELSE 'queued' END);
  END IF;
  IF EXISTS (SELECT 1 FROM pixel_identity_test.tasks WHERE task_id=p_task_id) THEN
    RAISE EXCEPTION 'task ID already belongs to another request' USING ERRCODE='23505';
  END IF;

  SELECT * INTO v_policy FROM pixel_identity_test.quota_policy WHERE singleton=true;
  IF NOT FOUND THEN RAISE EXCEPTION 'Pixel quota policy is unavailable' USING ERRCODE='P0001'; END IF;
  SELECT reserve_micros INTO v_reserve FROM pixel_identity_test.task_pricing
   WHERE task_kind=p_task_kind AND enabled=true;
  IF v_reserve IS NULL THEN RAISE EXCEPTION 'server task pricing is unavailable' USING ERRCODE='22023'; END IF;
  IF v_reserve>LEAST(v_account.per_task_cap_micros,v_policy.per_task_cap_micros) THEN
    RAISE EXCEPTION 'Pixel per-task cap exceeded' USING ERRCODE='P0001';
  END IF;

  SELECT count(*) INTO v_user_today FROM pixel_identity_test.tasks
   WHERE requested_by_user_id=p_verified_requester_id
     AND created_at>=date_trunc('day',now());
  SELECT count(*) INTO v_user_rolling FROM pixel_identity_test.tasks
   WHERE requested_by_user_id=p_verified_requester_id
     AND created_at>=now()-interval '24 hours';
  SELECT coalesce(sum(reserved_micros),0) INTO v_daily_spend FROM pixel_identity_test.tasks
   WHERE created_at>=date_trunc('day',now());
  SELECT coalesce(sum(reserved_micros),0) INTO v_monthly_spend FROM pixel_identity_test.tasks
   WHERE created_at>=date_trunc('month',now());
  SELECT count(*) INTO v_active FROM pixel_identity_test.tasks
   WHERE status='active';
  SELECT count(*) INTO v_queue_depth FROM pixel_identity_test.task_outbox
   WHERE state IN ('pending','leased');

  IF v_user_today>=v_policy.user_daily_task_cap
     OR v_user_rolling>=v_policy.user_rolling_24h_task_cap
     OR v_daily_spend+v_reserve>v_policy.global_daily_spend_cap_micros
     OR v_monthly_spend+v_reserve>v_policy.global_monthly_spend_cap_micros
     OR v_active>=v_policy.global_concurrency_cap
     OR v_queue_depth>=v_policy.queue_depth_cap
     OR v_account.available_micros<v_reserve THEN
    RAISE EXCEPTION 'Pixel Work quota or studio budget limit exceeded' USING ERRCODE='P0001';
  END IF;

  UPDATE pixel_identity_test.studio_budget_accounts
   SET available_micros=available_micros-v_reserve,
       reserved_micros=reserved_micros+v_reserve
   WHERE budget_account_id=p_budget_account_id;
  INSERT INTO pixel_identity_test.tasks(
    task_id,requested_by_user_id,budget_account_id,agent_key,idempotency_key,
    request_fingerprint,reserved_micros,task_kind,payload_envelope,status,execution_state
  ) VALUES (
    p_task_id,p_verified_requester_id,p_budget_account_id,'pixel_work',p_idempotency_key,
    p_request_fingerprint,v_reserve,p_task_kind,p_payload_envelope,'active','queued'
  );
  INSERT INTO pixel_identity_test.reservations(task_id,budget_account_id,reserved_micros,state)
  VALUES(p_task_id,p_budget_account_id,v_reserve,'held');
  INSERT INTO pixel_identity_test.budget_ledger(
    task_id,budget_account_id,entry_type,amount_micros,idempotency_key
  ) VALUES(p_task_id,p_budget_account_id,'hold',v_reserve,'pixel-hold:'||p_task_id::text);
  INSERT INTO pixel_identity_test.task_outbox(task_id,event_type,event_key,payload)
  VALUES(p_task_id,'pixel.task.requested','pixel-task-requested:'||p_task_id::text,
    jsonb_build_object('task_id',p_task_id,'agent_key','pixel_work'));

  RETURN jsonb_build_object('outcome','created','task_id',p_task_id,'status','queued');
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.get_pixel_work_task_status(
  p_task_id uuid, p_verified_requester_id uuid
) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_task pixel_identity_test.tasks%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  IF p_task_id IS NULL OR p_verified_requester_id IS NULL THEN
    RETURN jsonb_build_object('found',false);
  END IF;
  SELECT * INTO v_task FROM pixel_identity_test.tasks
   WHERE task_id=p_task_id AND requested_by_user_id=p_verified_requester_id;
  IF NOT FOUND THEN RETURN jsonb_build_object('found',false); END IF;
  RETURN jsonb_build_object(
    'found',true,'task_id',v_task.task_id,
    'requested_by_user_id',v_task.requested_by_user_id,
    'task_kind',v_task.task_kind,
    'status',CASE v_task.execution_state
      WHEN 'executing' THEN 'executing'
      WHEN 'completed' THEN 'completed'
      WHEN 'cancelled' THEN 'cancelled'
      WHEN 'provider_unknown' THEN 'provider_unknown'
      ELSE 'queued' END
  );
END; $$;

REVOKE ALL ON FUNCTION pixel_identity_test.admit_pixel_work_task(uuid,uuid,text,text,text,text,text,jsonb),
  pixel_identity_test.get_pixel_work_task_status(uuid,uuid)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION pixel_identity_test.admit_pixel_work_task(uuid,uuid,text,text,text,text,text,jsonb),
  pixel_identity_test.get_pixel_work_task_status(uuid,uuid) TO service_role;
-- Synthetic test harness only: allow service_role to tune quotas between contract cases.
GRANT SELECT, UPDATE ON pixel_identity_test.quota_policy,
  pixel_identity_test.task_pricing TO service_role;
