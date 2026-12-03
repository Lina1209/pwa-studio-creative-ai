-- Synthetic PG17 durable execution checkpoints and cancellation/crash recovery.
-- Run after pixel_work_queue_pg17_fixture.sql and its contract.
-- Never apply this fixture to Supabase or production.

ALTER TABLE pixel_identity_test.tasks
  ADD COLUMN IF NOT EXISTS execution_state text NOT NULL DEFAULT 'queued'
    CHECK (execution_state IN ('queued','executing','provider_unknown','completed','cancelled')),
  ADD COLUMN IF NOT EXISTS execution_started_at timestamptz,
  ADD COLUMN IF NOT EXISTS execution_idempotency_key text,
  ADD COLUMN IF NOT EXISTS cancel_requested_at timestamptz,
  ADD COLUMN IF NOT EXISTS last_checkpoint_at timestamptz;

CREATE OR REPLACE FUNCTION pixel_identity_test.sync_execution_terminal_state()
RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pixel_identity_test AS $$
BEGIN
  IF NEW.status='completed' THEN
    NEW.execution_state='completed';
  ELSIF NEW.status='cancelled' THEN
    NEW.execution_state='cancelled';
  END IF;
  RETURN NEW;
END; $$;
CREATE TRIGGER pixel_execution_terminal_state_sync
BEFORE UPDATE OF status ON pixel_identity_test.tasks
FOR EACH ROW EXECUTE FUNCTION pixel_identity_test.sync_execution_terminal_state();

CREATE TABLE pixel_identity_test.execution_checkpoints (
  checkpoint_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  task_id uuid NOT NULL REFERENCES pixel_identity_test.tasks(task_id),
  checkpoint_key text NOT NULL,
  checkpoint_payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(task_id,checkpoint_key)
);

CREATE INDEX pixel_execution_checkpoint_task_idx
  ON pixel_identity_test.execution_checkpoints(task_id,checkpoint_id);

-- Expired work that has not crossed the execution-start boundary may be reclaimed.
-- Once execution has started, expiry means the provider may have been called:
-- quarantine it for reconciliation instead of delivering it a second time.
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

  -- Quarantine any expired lease whose execution-start boundary was crossed.
  WITH expired AS (
    SELECT o.outbox_id,o.task_id FROM pixel_identity_test.task_outbox o
    JOIN pixel_identity_test.tasks t ON t.task_id=o.task_id
    WHERE o.state='leased' AND o.lease_until<=now()
      AND t.execution_state='executing'
    FOR UPDATE OF o SKIP LOCKED
  )
  UPDATE pixel_identity_test.task_outbox o SET state='dead_letter',
    lease_token=NULL,lease_owner=NULL,lease_until=NULL
  FROM expired e WHERE o.outbox_id=e.outbox_id;

  UPDATE pixel_identity_test.reservations r SET state='reconciliation_required'
   FROM pixel_identity_test.task_outbox o, pixel_identity_test.tasks t
   WHERE o.state='dead_letter' AND o.lease_token IS NULL
     AND o.task_id=t.task_id AND t.execution_state='executing'
     AND r.task_id=t.task_id AND r.state='held';
  UPDATE pixel_identity_test.tasks t SET execution_state='provider_unknown'
   FROM pixel_identity_test.task_outbox o
   WHERE o.task_id=t.task_id AND o.state='dead_letter'
     AND t.execution_state='executing';

  INSERT INTO pixel_identity_test.budget_ledger(task_id,budget_account_id,entry_type,amount_micros,idempotency_key)
  SELECT r.task_id,r.budget_account_id,'unknown',0,'pixel-execution-unknown:'||r.task_id::text
   FROM pixel_identity_test.reservations r
   JOIN pixel_identity_test.tasks t ON t.task_id=r.task_id
   JOIN pixel_identity_test.task_outbox o ON o.task_id=t.task_id
   WHERE t.execution_state='provider_unknown' AND r.state='reconciliation_required'
  ON CONFLICT ON CONSTRAINT budget_ledger_task_id_entry_type_key DO NOTHING;

  -- Expired queued leases are reclaimable; executing work is never selected again.
  UPDATE pixel_identity_test.task_outbox o SET state='dead_letter',
    lease_token=NULL,lease_owner=NULL,lease_until=NULL
   FROM pixel_identity_test.tasks t
   WHERE o.task_id=t.task_id AND o.state='leased' AND o.lease_until<=now()
     AND o.attempts>=o.max_attempts AND t.execution_state='queued';

  WITH candidate AS (
    SELECT o.outbox_id FROM pixel_identity_test.task_outbox o
    JOIN pixel_identity_test.tasks t ON t.task_id=o.task_id
    WHERE ((o.state='pending' AND o.available_at<=now())
       OR (o.state='leased' AND o.lease_until<=now()))
      AND o.attempts<o.max_attempts AND t.execution_state='queued'
      AND NOT EXISTS (SELECT 1 FROM pixel_identity_test.reservations r
        WHERE r.task_id=t.task_id AND r.state<>'held')
    ORDER BY o.available_at,o.outbox_id
    LIMIT 1 FOR UPDATE OF o SKIP LOCKED
  )
  UPDATE pixel_identity_test.task_outbox o
     SET state='leased',attempts=o.attempts+1,
         lease_token=gen_random_uuid(),lease_owner=p_worker_id,
         lease_until=now()+make_interval(secs=>p_lease_seconds),
         lease_generation=o.lease_generation+1
    FROM candidate c WHERE o.outbox_id=c.outbox_id
  RETURNING o.* INTO v_claimed;
  IF NOT FOUND THEN RETURN; END IF;
  RETURN QUERY SELECT v_claimed.outbox_id,v_claimed.task_id,v_claimed.lease_token,
    v_claimed.lease_generation,v_claimed.attempts,v_claimed.lease_until;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.start_task_execution(
  p_outbox_id bigint,p_lease_token uuid,p_lease_generation bigint,p_worker_id text
) RETURNS TABLE(started boolean,task_id uuid,execution_idempotency_key text)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_outbox pixel_identity_test.task_outbox%ROWTYPE;
        v_task pixel_identity_test.tasks%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  SELECT * INTO v_outbox FROM pixel_identity_test.task_outbox
   WHERE outbox_id=p_outbox_id FOR UPDATE;
  IF NOT FOUND OR v_outbox.state<>'leased' OR v_outbox.lease_token IS DISTINCT FROM p_lease_token
    OR v_outbox.lease_generation<>p_lease_generation OR v_outbox.lease_owner IS DISTINCT FROM p_worker_id
    OR v_outbox.lease_until IS NULL OR v_outbox.lease_until<=now() THEN
    RAISE EXCEPTION 'lease lost before execution start' USING ERRCODE='55000';
  END IF;
  SELECT t.* INTO v_task FROM pixel_identity_test.tasks AS t
   WHERE t.task_id=v_outbox.task_id FOR UPDATE;
  IF v_task.execution_state='executing' THEN
    RETURN QUERY SELECT false,v_task.task_id,v_task.execution_idempotency_key;
    RETURN;
  END IF;
  IF v_task.execution_state<>'queued' OR v_task.cancel_requested_at IS NOT NULL THEN
    RAISE EXCEPTION 'task is not eligible to start execution' USING ERRCODE='23514';
  END IF;
  UPDATE pixel_identity_test.tasks AS t SET execution_state='executing',
    execution_started_at=COALESCE(t.execution_started_at,now()),
    execution_idempotency_key=COALESCE(t.execution_idempotency_key,'pixel-task:'||t.task_id::text)
   WHERE t.task_id=v_task.task_id;
  RETURN QUERY SELECT true,v_task.task_id,'pixel-task:'||v_task.task_id::text;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.record_execution_checkpoint(
  p_outbox_id bigint,p_lease_token uuid,p_lease_generation bigint,p_worker_id text,
  p_checkpoint_key text,p_checkpoint_payload jsonb
) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_task_id uuid; v_checkpoint_id bigint; v_existing jsonb;
BEGIN
  IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  SELECT task_id INTO v_task_id FROM pixel_identity_test.task_outbox
   WHERE outbox_id=p_outbox_id AND state='leased' AND lease_token=p_lease_token
     AND lease_generation=p_lease_generation AND lease_owner=p_worker_id AND lease_until>now()
   FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'lease lost before checkpoint' USING ERRCODE='55000'; END IF;
  IF NOT EXISTS (SELECT 1 FROM pixel_identity_test.tasks
    WHERE task_id=v_task_id AND execution_state='executing') THEN
    RAISE EXCEPTION 'execution has not started' USING ERRCODE='23514';
  END IF;
  IF p_checkpoint_key IS NULL OR length(trim(p_checkpoint_key))=0 OR length(p_checkpoint_key)>128
     OR p_checkpoint_payload IS NULL OR jsonb_typeof(p_checkpoint_payload)<>'object' THEN
    RAISE EXCEPTION 'invalid checkpoint payload' USING ERRCODE='22023';
  END IF;
  SELECT checkpoint_id,checkpoint_payload INTO v_checkpoint_id,v_existing
   FROM pixel_identity_test.execution_checkpoints
   WHERE task_id=v_task_id AND checkpoint_key=p_checkpoint_key;
  IF FOUND THEN
    IF v_existing<>p_checkpoint_payload THEN
      RAISE EXCEPTION 'checkpoint key reused with different payload' USING ERRCODE='23505';
    END IF;
    RETURN v_checkpoint_id;
  END IF;
  INSERT INTO pixel_identity_test.execution_checkpoints(task_id,checkpoint_key,checkpoint_payload)
  VALUES(v_task_id,p_checkpoint_key,p_checkpoint_payload) RETURNING checkpoint_id INTO v_checkpoint_id;
  UPDATE pixel_identity_test.tasks SET last_checkpoint_at=now() WHERE task_id=v_task_id;
  RETURN v_checkpoint_id;
END; $$;

-- A reservation can only be released while execution is still queued.
CREATE OR REPLACE FUNCTION pixel_identity_test.release_task(
  p_task_id uuid, p_reason text
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_res pixel_identity_test.reservations%ROWTYPE; v_execution_state text;
BEGIN
  IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  SELECT execution_state INTO v_execution_state FROM pixel_identity_test.tasks
   WHERE task_id=p_task_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'task not found' USING ERRCODE='P0002'; END IF;
  IF v_execution_state<>'queued' THEN
    RAISE EXCEPTION 'started or uncertain execution cannot release its reservation' USING ERRCODE='23514';
  END IF;
  SELECT * INTO v_res FROM pixel_identity_test.reservations WHERE task_id=p_task_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'reservation not found' USING ERRCODE='P0002'; END IF;
  IF v_res.state='released' THEN RETURN; END IF;
  IF v_res.state<>'held' THEN RAISE EXCEPTION 'only a confirmed pre-execution hold can be released' USING ERRCODE='23514'; END IF;
  IF p_reason IS NULL OR length(trim(p_reason))=0 THEN RAISE EXCEPTION 'release reason required' USING ERRCODE='22023'; END IF;
  UPDATE pixel_identity_test.studio_budget_accounts
   SET reserved_micros=reserved_micros-v_res.reserved_micros,
       available_micros=available_micros+v_res.reserved_micros
   WHERE budget_account_id=v_res.budget_account_id AND reserved_micros>=v_res.reserved_micros;
  IF NOT FOUND THEN RAISE EXCEPTION 'reservation/account balance mismatch' USING ERRCODE='23514'; END IF;
  UPDATE pixel_identity_test.reservations SET state='released',settled_at=now() WHERE task_id=p_task_id;
  UPDATE pixel_identity_test.tasks SET status='cancelled' WHERE task_id=p_task_id;
  INSERT INTO pixel_identity_test.budget_ledger(task_id,budget_account_id,entry_type,amount_micros,idempotency_key)
  VALUES(p_task_id,v_res.budget_account_id,'release',v_res.reserved_micros,'pixel-release:'||p_task_id::text);
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.get_execution_control(
 p_outbox_id bigint,p_lease_token uuid,p_lease_generation bigint,p_worker_id text
) RETURNS TABLE(cancel_requested boolean,execution_state text,execution_idempotency_key text)
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
BEGIN
 IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
  RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
 END IF;
 RETURN QUERY
 SELECT t.cancel_requested_at IS NOT NULL,t.execution_state,t.execution_idempotency_key
 FROM pixel_identity_test.task_outbox o JOIN pixel_identity_test.tasks t ON t.task_id=o.task_id
 WHERE o.outbox_id=p_outbox_id AND o.state='leased' AND o.lease_token=p_lease_token
  AND o.lease_generation=p_lease_generation AND o.lease_owner=p_worker_id AND o.lease_until>now();
 IF NOT FOUND THEN RAISE EXCEPTION 'lease lost while reading execution control' USING ERRCODE='55000'; END IF;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.settle_executed_task(
 p_outbox_id bigint,p_lease_token uuid,p_lease_generation bigint,p_worker_id text,
 p_provider_key text,p_usage_reference text,p_actual_cost_micros bigint
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_task_id uuid;
BEGIN
 IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
  RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
 END IF;
 SELECT task_id INTO v_task_id FROM pixel_identity_test.task_outbox
  WHERE outbox_id=p_outbox_id AND state='leased' AND lease_token=p_lease_token
   AND lease_generation=p_lease_generation AND lease_owner=p_worker_id AND lease_until>now()
  FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'lease lost before execution settlement' USING ERRCODE='55000'; END IF;
 PERFORM 1 FROM pixel_identity_test.reservations
  WHERE task_id=v_task_id AND state='held' FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'active reservation not found for execution settlement' USING ERRCODE='23514'; END IF;
 PERFORM 1 FROM pixel_identity_test.tasks
  WHERE task_id=v_task_id AND execution_state='executing' FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'task is not in executing state' USING ERRCODE='23514'; END IF;
 PERFORM pixel_identity_test.settle_task(v_task_id,p_provider_key,p_usage_reference,p_actual_cost_micros);
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.settle_cancelled_task(
 p_outbox_id bigint,p_lease_token uuid,p_lease_generation bigint,p_worker_id text,
 p_provider_key text,p_usage_reference text,p_actual_cost_micros bigint
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_task_id uuid;
BEGIN
 IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
  RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
 END IF;
 -- Keep lock ordering aligned with claim/ack: outbox, reservation, then task.
 SELECT task_id INTO v_task_id FROM pixel_identity_test.task_outbox
  WHERE outbox_id=p_outbox_id AND state='leased' AND lease_token=p_lease_token
   AND lease_generation=p_lease_generation AND lease_owner=p_worker_id AND lease_until>now()
  FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'lease lost before cancellation settlement' USING ERRCODE='55000'; END IF;
 PERFORM 1 FROM pixel_identity_test.reservations
  WHERE task_id=v_task_id AND state='held' FOR UPDATE;
 IF NOT FOUND THEN RAISE EXCEPTION 'active reservation not found for cancelled execution' USING ERRCODE='23514'; END IF;
 PERFORM 1 FROM pixel_identity_test.tasks
  WHERE task_id=v_task_id AND execution_state='executing' AND cancel_requested_at IS NOT NULL
  FOR UPDATE;
 IF NOT FOUND THEN
  RAISE EXCEPTION 'task has no active cooperative cancellation request' USING ERRCODE='23514';
 END IF;
 -- Account for provider work already performed; never refund as pre-start.
 PERFORM pixel_identity_test.settle_task(v_task_id,p_provider_key,p_usage_reference,p_actual_cost_micros);
 UPDATE pixel_identity_test.tasks SET status='cancelled' WHERE task_id=v_task_id;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.request_task_cancel(p_task_id uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_outbox pixel_identity_test.task_outbox%ROWTYPE;
        v_task pixel_identity_test.tasks%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role',true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  SELECT * INTO v_outbox FROM pixel_identity_test.task_outbox
   WHERE task_id=p_task_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'task outbox event not found' USING ERRCODE='P0002'; END IF;
  SELECT * INTO v_task FROM pixel_identity_test.tasks WHERE task_id=p_task_id FOR UPDATE;
  IF v_task.execution_state IN ('completed','cancelled','provider_unknown') THEN
    RETURN v_task.execution_state;
  ELSIF v_task.execution_state='executing' THEN
    UPDATE pixel_identity_test.tasks SET cancel_requested_at=COALESCE(cancel_requested_at,now())
     WHERE task_id=p_task_id;
    RETURN 'cancellation_requested';
  END IF;
  IF v_task.execution_state='queued' THEN
    PERFORM pixel_identity_test.release_task(p_task_id,'cancelled_before_execution');
    UPDATE pixel_identity_test.task_outbox SET state='delivered',
      lease_token=NULL,lease_owner=NULL,lease_until=NULL WHERE outbox_id=v_outbox.outbox_id;
    UPDATE pixel_identity_test.tasks SET execution_state='cancelled' WHERE task_id=p_task_id;
    RETURN 'cancelled';
  END IF;
  RAISE EXCEPTION 'unsupported execution state' USING ERRCODE='23514';
END; $$;

REVOKE ALL ON pixel_identity_test.execution_checkpoints FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT ON pixel_identity_test.execution_checkpoints TO service_role;
GRANT USAGE,SELECT ON SEQUENCE pixel_identity_test.execution_checkpoints_checkpoint_id_seq TO service_role;
REVOKE ALL ON FUNCTION pixel_identity_test.settle_executed_task(bigint,uuid,bigint,text,text,text,bigint) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION pixel_identity_test.settle_executed_task(bigint,uuid,bigint,text,text,text,bigint) TO service_role;
REVOKE ALL ON FUNCTION pixel_identity_test.get_execution_control(bigint,uuid,bigint,text),
  pixel_identity_test.settle_cancelled_task(bigint,uuid,bigint,text,text,text,bigint) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION pixel_identity_test.get_execution_control(bigint,uuid,bigint,text),
  pixel_identity_test.settle_cancelled_task(bigint,uuid,bigint,text,text,text,bigint) TO service_role;
REVOKE ALL ON FUNCTION pixel_identity_test.start_task_execution(bigint,uuid,bigint,text),
  pixel_identity_test.record_execution_checkpoint(bigint,uuid,bigint,text,text,jsonb),
  pixel_identity_test.request_task_cancel(uuid) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION pixel_identity_test.start_task_execution(bigint,uuid,bigint,text),
  pixel_identity_test.record_execution_checkpoint(bigint,uuid,bigint,text,text,jsonb),
  pixel_identity_test.request_task_cancel(uuid) TO service_role;
