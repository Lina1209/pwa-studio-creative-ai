-- Synthetic PostgreSQL 17-only Pixel Work reservation and settlement ledger.
-- Run after pixel_work_identity and pixel_work_quota fixtures/contracts.
-- Never apply this fixture to Supabase or production.
ALTER TABLE pixel_identity_test.studio_budget_accounts
  ADD COLUMN IF NOT EXISTS spent_micros bigint NOT NULL DEFAULT 0 CHECK (spent_micros >= 0);

CREATE TABLE pixel_identity_test.reservations (
  task_id uuid PRIMARY KEY REFERENCES pixel_identity_test.tasks(task_id),
  budget_account_id text NOT NULL REFERENCES pixel_identity_test.studio_budget_accounts(budget_account_id),
  reserved_micros bigint NOT NULL CHECK (reserved_micros > 0),
  state text NOT NULL CHECK (state IN ('held','reconciliation_required','settled','released')),
  created_at timestamptz NOT NULL DEFAULT now(),
  settled_at timestamptz
);

CREATE TABLE pixel_identity_test.provider_usage (
  task_id uuid PRIMARY KEY REFERENCES pixel_identity_test.tasks(task_id),
  provider_key text NOT NULL,
  usage_reference text NOT NULL,
  actual_cost_micros bigint NOT NULL CHECK (actual_cost_micros >= 0),
  recorded_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(provider_key, usage_reference)
);

CREATE TABLE pixel_identity_test.task_outbox (
  outbox_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  task_id uuid NOT NULL REFERENCES pixel_identity_test.tasks(task_id),
  event_type text NOT NULL CHECK (event_type IN ('pixel.task.requested')),
  event_key text NOT NULL UNIQUE,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  state text NOT NULL DEFAULT 'pending' CHECK (state IN ('pending','leased','delivered','dead_letter')),
  attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  available_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(task_id, event_type)
);

CREATE TABLE pixel_identity_test.budget_ledger (
  ledger_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  task_id uuid NOT NULL REFERENCES pixel_identity_test.tasks(task_id),
  budget_account_id text NOT NULL REFERENCES pixel_identity_test.studio_budget_accounts(budget_account_id),
  entry_type text NOT NULL CHECK (entry_type IN ('hold','settlement','release','unknown')),
  amount_micros bigint NOT NULL CHECK (amount_micros >= 0),
  idempotency_key text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(task_id, entry_type)
);

CREATE OR REPLACE FUNCTION pixel_identity_test.admit_task_with_ledger(
  p_verified_requester_id uuid, p_budget_account_id text, p_task_kind text,
  p_idempotency_key text, p_request_fingerprint text
) RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE
  v_task_id uuid;
  v_task pixel_identity_test.tasks%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  -- Nested function call and ledger writes share this outer transaction.
  v_task_id := pixel_identity_test.admit_task_with_quotas(
    p_verified_requester_id, p_budget_account_id, p_task_kind,
    p_idempotency_key, p_request_fingerprint
  );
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

CREATE OR REPLACE FUNCTION pixel_identity_test.mark_reconciliation_required(
  p_task_id uuid, p_event_key text
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_res pixel_identity_test.reservations%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  SELECT * INTO v_res FROM pixel_identity_test.reservations WHERE task_id=p_task_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'reservation not found' USING ERRCODE='P0002'; END IF;
  IF v_res.state IN ('settled','released') THEN RETURN; END IF;
  UPDATE pixel_identity_test.reservations SET state='reconciliation_required' WHERE task_id=p_task_id;
  INSERT INTO pixel_identity_test.budget_ledger(task_id,budget_account_id,entry_type,amount_micros,idempotency_key)
  VALUES(p_task_id,v_res.budget_account_id,'unknown',0,p_event_key)
  ON CONFLICT(task_id,entry_type) DO NOTHING;
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.settle_task(
  p_task_id uuid, p_provider_key text, p_usage_reference text, p_actual_cost_micros bigint
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_res pixel_identity_test.reservations%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  IF p_provider_key IS NULL OR length(trim(p_provider_key))=0 OR p_usage_reference IS NULL OR
     length(trim(p_usage_reference))=0 OR p_actual_cost_micros IS NULL OR p_actual_cost_micros<0 THEN
    RAISE EXCEPTION 'invalid provider usage' USING ERRCODE='22023';
  END IF;
  SELECT * INTO v_res FROM pixel_identity_test.reservations WHERE task_id=p_task_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'reservation not found' USING ERRCODE='P0002'; END IF;
  IF v_res.state='settled' THEN
    IF EXISTS (SELECT 1 FROM pixel_identity_test.provider_usage
      WHERE task_id=p_task_id AND provider_key=p_provider_key AND usage_reference=p_usage_reference AND actual_cost_micros=p_actual_cost_micros) THEN RETURN; END IF;
    RAISE EXCEPTION 'conflicting duplicate settlement' USING ERRCODE='23505';
  END IF;
  IF v_res.state='released' THEN RAISE EXCEPTION 'released reservation cannot be settled' USING ERRCODE='23514'; END IF;
  IF p_actual_cost_micros>v_res.reserved_micros THEN
    RAISE EXCEPTION 'actual provider cost exceeds approved reservation cap' USING ERRCODE='22003';
  END IF;
  INSERT INTO pixel_identity_test.provider_usage(task_id,provider_key,usage_reference,actual_cost_micros)
  VALUES(p_task_id,p_provider_key,p_usage_reference,p_actual_cost_micros);
  UPDATE pixel_identity_test.studio_budget_accounts
  SET reserved_micros=reserved_micros-v_res.reserved_micros,
      available_micros=available_micros+(v_res.reserved_micros-p_actual_cost_micros),
      spent_micros=spent_micros+p_actual_cost_micros
  WHERE budget_account_id=v_res.budget_account_id
    AND reserved_micros>=v_res.reserved_micros;
  IF NOT FOUND THEN RAISE EXCEPTION 'reservation/account balance mismatch' USING ERRCODE='23514'; END IF;
  UPDATE pixel_identity_test.reservations SET state='settled',settled_at=now() WHERE task_id=p_task_id;
  UPDATE pixel_identity_test.tasks SET status='completed' WHERE task_id=p_task_id;
  INSERT INTO pixel_identity_test.budget_ledger(task_id,budget_account_id,entry_type,amount_micros,idempotency_key)
  VALUES(p_task_id,v_res.budget_account_id,'settlement',p_actual_cost_micros,'pixel-settlement:'||p_task_id::text);
END; $$;

CREATE OR REPLACE FUNCTION pixel_identity_test.release_task(
  p_task_id uuid, p_reason text
) RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test AS $$
DECLARE v_res pixel_identity_test.reservations%ROWTYPE;
BEGIN
  IF current_setting('request.jwt.claim.role', true) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE='42501';
  END IF;
  SELECT * INTO v_res FROM pixel_identity_test.reservations WHERE task_id=p_task_id FOR UPDATE;
  IF NOT FOUND THEN RAISE EXCEPTION 'reservation not found' USING ERRCODE='P0002'; END IF;
  IF v_res.state='released' THEN RETURN; END IF;
  IF v_res.state<>'held' THEN RAISE EXCEPTION 'only a confirmed pre-execution hold can be released' USING ERRCODE='23514'; END IF;
  IF p_reason IS NULL OR length(trim(p_reason))=0 THEN RAISE EXCEPTION 'release reason required' USING ERRCODE='22023'; END IF;
  UPDATE pixel_identity_test.studio_budget_accounts
  SET reserved_micros=reserved_micros-v_res.reserved_micros,
      available_micros=available_micros+v_res.reserved_micros
  WHERE budget_account_id=v_res.budget_account_id
    AND reserved_micros>=v_res.reserved_micros;
  IF NOT FOUND THEN RAISE EXCEPTION 'reservation/account balance mismatch' USING ERRCODE='23514'; END IF;
  UPDATE pixel_identity_test.reservations SET state='released',settled_at=now() WHERE task_id=p_task_id;
  UPDATE pixel_identity_test.tasks SET status='cancelled' WHERE task_id=p_task_id;
  INSERT INTO pixel_identity_test.budget_ledger(task_id,budget_account_id,entry_type,amount_micros,idempotency_key)
  VALUES(p_task_id,v_res.budget_account_id,'release',v_res.reserved_micros,'pixel-release:'||p_task_id::text);
END; $$;

REVOKE ALL ON ALL TABLES IN SCHEMA pixel_identity_test FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE ON pixel_identity_test.users,
  pixel_identity_test.studio_budget_accounts, pixel_identity_test.tasks,
  pixel_identity_test.reservations, pixel_identity_test.provider_usage,
  pixel_identity_test.budget_ledger, pixel_identity_test.task_outbox TO service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA pixel_identity_test TO service_role;
GRANT EXECUTE ON FUNCTION pixel_identity_test.admit_task_with_ledger(uuid,text,text,text,text),
  pixel_identity_test.mark_reconciliation_required(uuid,text),
  pixel_identity_test.settle_task(uuid,text,text,bigint),
  pixel_identity_test.release_task(uuid,text) TO service_role;
REVOKE ALL ON FUNCTION pixel_identity_test.admit_task_with_ledger(uuid,text,text,text,text),
  pixel_identity_test.mark_reconciliation_required(uuid,text),
  pixel_identity_test.settle_task(uuid,text,text,bigint),
  pixel_identity_test.release_task(uuid,text) FROM PUBLIC, anon, authenticated;
