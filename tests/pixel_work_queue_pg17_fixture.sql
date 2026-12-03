-- Synthetic PostgreSQL 17-only Pixel Work outbox leasing and recovery.
-- Run after pixel_work_ledger_pg17_fixture.sql and its contract.
-- Never apply this fixture to Supabase or production.
ALTER TABLE pixel_identity_test.quota_policy
  ADD COLUMN IF NOT EXISTS queue_depth_cap integer NOT NULL DEFAULT 50 CHECK (queue_depth_cap > 0);

ALTER TABLE pixel_identity_test.task_outbox
  ADD COLUMN IF NOT EXISTS lease_token uuid,
  ADD COLUMN IF NOT EXISTS lease_owner text,
  ADD COLUMN IF NOT EXISTS lease_until timestamptz,
  ADD COLUMN IF NOT EXISTS lease_generation bigint NOT NULL DEFAULT 0 CHECK (lease_generation >= 0),
  ADD COLUMN IF NOT EXISTS max_attempts integer NOT NULL DEFAULT 5 CHECK (max_attempts > 0);

CREATE INDEX pixel_task_outbox_claim_idx
  ON pixel_identity_test.task_outbox(state, available_at, lease_until, outbox_id);

CREATE OR REPLACE FUNCTION pixel_identity_test.admit_task_with_ledger(
  p_verified_requester_id uuid, p_budget_account_id text, p_task_kind text,
  p_idempotency_key text, p_request_fingerprint text
) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE
  v_task_id uuid;
  v_task pixel_identity_test.tasks%ROWTYPE;
  v_queue_depth bigint;
  v_queue_cap integer;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  -- The nested admission locks the studio account. A new task is rolled back
  -- below if queue depth is full; an idempotent retry of an existing task
  -- remains valid even when the queue has since filled.
  v_task_id := pixel_identity_test.admit_task_with_quotas(
    p_verified_requester_id, p_budget_account_id, p_task_kind,
    p_idempotency_key, p_request_fingerprint
  );
  SELECT queue_depth_cap INTO v_queue_cap FROM pixel_identity_test.quota_policy WHERE singleton=true;
  IF v_queue_cap IS NULL THEN RAISE EXCEPTION 'queue-depth policy missing' USING ERRCODE='P0001'; END IF;
  SELECT count(*) INTO v_queue_depth FROM pixel_identity_test.task_outbox
   WHERE state IN ('pending','leased');
  IF NOT EXISTS (SELECT 1 FROM pixel_identity_test.task_outbox WHERE task_id=v_task_id)
     AND v_queue_depth >= v_queue_cap THEN
    RAISE EXCEPTION 'Pixel queue depth cap reached' USING ERRCODE='P0001';
  END IF;
  SELECT * INTO v_task FROM pixel_identity_test.tasks WHERE task_id=v_task_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'admitted task not found' USING ERRCODE='P0002'; END IF;
  INSERT INTO pixel_identity_test.reservations(task_id,budget_account_id,reserved_micros,state)
  VALUES(v_task.task_id,v_task.budget_account_id,v_task.reserved_micros,'held')
  ON CONFLICT(task_id) DO NOTHING;
  INSERT INTO pixel_identity_test.budget_ledger(task_id,budget_account_id,entry_type,amount_micros,idempotency_key)
  VALUES(v_task.task_id,v_task.budget_account_id,'hold',v_task.reserved_micros,'pixel-hold:'||v_task.task_id::text)
  ON CONFLICT(task_id,entry_type) DO NOTHING;
  INSERT INTO pixel_identity_test.task_outbox(task_id,event_type,event_key,payload)
  VALUES(v_task.task_id,'pixel.task.requested','pixel-task-requested:'||v_task.task_id::text,
    jsonb_build_object('task_id',v_task.task_id,'agent_key','pixel_work'))
  ON CONFLICT(task_id,event_type) DO NOTHING;
  RETURN v_task_id;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.claim_next_task(
  p_worker_id text, p_lease_seconds integer DEFAULT 60
) RETURNS TABLE(outbox_id bigint, task_id uuid, lease_token uuid,
                lease_generation bigint, attempts integer, lease_until timestamptz)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_claimed pixel_identity_test.task_outbox%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  IF p_worker_id IS NULL OR length(trim(p_worker_id))=0 OR length(p_worker_id)>128
     OR p_lease_seconds IS NULL OR p_lease_seconds NOT BETWEEN 5 AND 900 THEN
    RAISE EXCEPTION 'invalid worker lease parameters' USING ERRCODE='22023';
  END IF;
  UPDATE pixel_identity_test.task_outbox o SET state='dead_letter',
    lease_token=NULL, lease_owner=NULL, lease_until=NULL
   WHERE o.state='leased' AND o.lease_until<=now() AND o.attempts>=o.max_attempts;
  WITH candidate AS (
    SELECT o.outbox_id FROM pixel_identity_test.task_outbox o
     WHERE ((o.state='pending' AND o.available_at<=now())
       OR (o.state='leased' AND o.lease_until<=now()))
       AND o.attempts<o.max_attempts
     ORDER BY o.available_at,o.outbox_id
     LIMIT 1 FOR UPDATE SKIP LOCKED
  )
  UPDATE pixel_identity_test.task_outbox o
     SET state='leased', attempts=o.attempts+1,
         lease_token=gen_random_uuid(), lease_owner=p_worker_id,
         lease_until=now()+make_interval(secs=>p_lease_seconds),
         lease_generation=o.lease_generation+1
    FROM candidate c WHERE o.outbox_id=c.outbox_id
  RETURNING o.* INTO v_claimed;
  IF NOT FOUND THEN RETURN; END IF;
  RETURN QUERY SELECT v_claimed.outbox_id,v_claimed.task_id,v_claimed.lease_token,
    v_claimed.lease_generation,v_claimed.attempts,v_claimed.lease_until;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.heartbeat_task_lease(
  p_outbox_id bigint, p_lease_token uuid, p_lease_generation bigint,
  p_worker_id text, p_lease_seconds integer DEFAULT 60
) RETURNS timestamptz LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_until timestamptz;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  IF p_lease_seconds IS NULL OR p_lease_seconds NOT BETWEEN 5 AND 900 THEN
    RAISE EXCEPTION 'invalid lease duration' USING ERRCODE='22023';
  END IF;
  UPDATE pixel_identity_test.task_outbox SET lease_until=now()+make_interval(secs=>p_lease_seconds)
   WHERE outbox_id=p_outbox_id AND state='leased' AND lease_token=p_lease_token
     AND lease_generation=p_lease_generation AND lease_owner=p_worker_id AND lease_until>now()
  RETURNING lease_until INTO v_until;
  IF NOT FOUND THEN RAISE EXCEPTION 'lease lost or stale worker token' USING ERRCODE='55000'; END IF;
  RETURN v_until;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.acknowledge_task(
  p_outbox_id bigint, p_lease_token uuid, p_lease_generation bigint, p_worker_id text
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_outbox pixel_identity_test.task_outbox%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  -- Fence stale workers first, then require durable terminal task and ledger state.
  SELECT * INTO v_outbox FROM pixel_identity_test.task_outbox
   WHERE outbox_id=p_outbox_id FOR UPDATE;
  IF NOT FOUND OR v_outbox.state<>'leased' OR v_outbox.lease_token IS DISTINCT FROM p_lease_token
     OR v_outbox.lease_generation<>p_lease_generation OR v_outbox.lease_owner IS DISTINCT FROM p_worker_id
     OR v_outbox.lease_until IS NULL OR v_outbox.lease_until<=now() THEN
    RAISE EXCEPTION 'lease lost or stale worker cannot acknowledge' USING ERRCODE='55000';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pixel_identity_test.tasks t
    JOIN pixel_identity_test.reservations r ON r.task_id=t.task_id
    WHERE t.task_id=v_outbox.task_id AND t.status IN ('completed','cancelled')
      AND r.state IN ('settled','released')
  ) THEN
    RAISE EXCEPTION 'task must reach a durable terminal state before acknowledgement' USING ERRCODE='23514';
  END IF;
  UPDATE pixel_identity_test.task_outbox SET state='delivered',
    lease_token=NULL,lease_owner=NULL,lease_until=NULL
   WHERE outbox_id=p_outbox_id;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.retry_task(
  p_outbox_id bigint, p_lease_token uuid, p_lease_generation bigint,
  p_worker_id text, p_delay_seconds integer DEFAULT 0
) RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_state text;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  IF p_delay_seconds IS NULL OR p_delay_seconds NOT BETWEEN 0 AND 86400 THEN
    RAISE EXCEPTION 'invalid retry delay' USING ERRCODE='22023';
  END IF;
  -- Never retry a task whose provider outcome is unknown or whose hold is terminal.
  IF NOT EXISTS (
    SELECT 1 FROM pixel_identity_test.task_outbox o
    JOIN pixel_identity_test.reservations r ON r.task_id=o.task_id
    WHERE o.outbox_id=p_outbox_id AND r.state='held'
  ) THEN
    RAISE EXCEPTION 'only a task with a confirmed held reservation may be retried' USING ERRCODE='23514';
  END IF;
  UPDATE pixel_identity_test.task_outbox SET
    state=CASE WHEN attempts>=max_attempts THEN 'dead_letter' ELSE 'pending' END,
    available_at=now()+make_interval(secs=>p_delay_seconds),
    lease_token=NULL,lease_owner=NULL,lease_until=NULL
   WHERE outbox_id=p_outbox_id AND state='leased' AND lease_token=p_lease_token
     AND lease_generation=p_lease_generation AND lease_owner=p_worker_id AND lease_until>now()
  RETURNING state INTO v_state;
  IF NOT FOUND THEN RAISE EXCEPTION 'lease lost or stale worker cannot retry' USING ERRCODE='55000'; END IF;
  RETURN v_state;
END; $$;

REVOKE ALL ON FUNCTION pixel_identity_test.claim_next_task(text,integer),
  pixel_identity_test.heartbeat_task_lease(bigint,uuid,bigint,text,integer),
  pixel_identity_test.acknowledge_task(bigint,uuid,bigint,text),
  pixel_identity_test.retry_task(bigint,uuid,bigint,text,integer)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION pixel_identity_test.claim_next_task(text,integer),
  pixel_identity_test.heartbeat_task_lease(bigint,uuid,bigint,text,integer),
  pixel_identity_test.acknowledge_task(bigint,uuid,bigint,text),
  pixel_identity_test.retry_task(bigint,uuid,bigint,text,integer) TO service_role;
