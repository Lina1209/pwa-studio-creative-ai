-- Isolated trusted-identity handoff contract for Pixel Work.
-- Synthetic PostgreSQL 17 only. Never apply to Supabase/production.
-- The API must verify the user's Supabase JWT before calling this service-only RPC.
-- The RPC persists the explicit verified requester separately from the studio account.

CREATE SCHEMA IF NOT EXISTS pixel_identity_test;

CREATE TABLE pixel_identity_test.users (
  user_id uuid PRIMARY KEY
);

CREATE TABLE pixel_identity_test.studio_budget_accounts (
  budget_account_id text PRIMARY KEY CHECK (budget_account_id = 'studio-pixel-operating-account'),
  available_micros bigint NOT NULL CHECK (available_micros >= 0),
  reserved_micros bigint NOT NULL DEFAULT 0 CHECK (reserved_micros >= 0),
  per_task_cap_micros bigint NOT NULL CHECK (per_task_cap_micros >= 0),
  enabled boolean NOT NULL DEFAULT false
);

CREATE TABLE pixel_identity_test.tasks (
  task_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  requested_by_user_id uuid NOT NULL REFERENCES pixel_identity_test.users(user_id),
  budget_account_id text NOT NULL REFERENCES pixel_identity_test.studio_budget_accounts(budget_account_id),
  agent_key text NOT NULL DEFAULT 'pixel_work' CHECK (agent_key = 'pixel_work'),
  idempotency_key text NOT NULL,
  request_fingerprint text NOT NULL,
  reserved_micros bigint NOT NULL CHECK (reserved_micros > 0),
  UNIQUE (requested_by_user_id, agent_key, idempotency_key)
);

CREATE OR REPLACE FUNCTION pixel_identity_test.admit_task(
  p_verified_requester_id uuid,
  p_budget_account_id text,
  p_idempotency_key text,
  p_request_fingerprint text
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, pixel_identity_test
AS $$
DECLARE
  v_account pixel_identity_test.studio_budget_accounts%ROWTYPE;
  v_existing pixel_identity_test.tasks%ROWTYPE;
  v_task_id uuid;
  v_reserve bigint;
BEGIN
  -- This claim is supplied by the privileged PostgREST service-role request.
  -- It identifies the caller class, NOT the end user. End-user identity is the
  -- explicit parameter populated only after backend JWT verification.
  IF current_setting('request.jwt.claim.role', true) <> 'service_role' THEN
    RAISE EXCEPTION 'trusted backend service role required' USING ERRCODE = '42501';
  END IF;
  IF p_verified_requester_id IS NULL OR NOT EXISTS (
    SELECT 1 FROM pixel_identity_test.users u WHERE u.user_id = p_verified_requester_id
  ) THEN
    RAISE EXCEPTION 'verified requester is required' USING ERRCODE = '28000';
  END IF;
  IF p_budget_account_id IS DISTINCT FROM 'studio-pixel-operating-account' THEN
    RAISE EXCEPTION 'only the studio Pixel operating account is permitted' USING ERRCODE = '22023';
  END IF;
  IF p_idempotency_key IS NULL OR length(trim(p_idempotency_key)) = 0
     OR length(p_idempotency_key) > 128
     OR p_request_fingerprint IS NULL OR length(trim(p_request_fingerprint)) = 0 THEN
    RAISE EXCEPTION 'invalid idempotency metadata' USING ERRCODE = '22023';
  END IF;

  SELECT * INTO v_account
  FROM pixel_identity_test.studio_budget_accounts
  WHERE budget_account_id = p_budget_account_id
  FOR UPDATE;
  IF NOT FOUND OR NOT v_account.enabled THEN
    RAISE EXCEPTION 'studio Pixel budget is disabled or missing' USING ERRCODE = 'P0001';
  END IF;

  SELECT * INTO v_existing FROM pixel_identity_test.tasks
  WHERE requested_by_user_id = p_verified_requester_id
    AND agent_key = 'pixel_work'
    AND idempotency_key = p_idempotency_key;
  IF FOUND THEN
    IF v_existing.request_fingerprint <> p_request_fingerprint THEN
      RAISE EXCEPTION 'idempotency fingerprint mismatch' USING ERRCODE = '23505';
    END IF;
    RETURN v_existing.task_id;
  END IF;

  v_reserve := 100;
  IF v_reserve > v_account.per_task_cap_micros OR v_account.available_micros < v_reserve THEN
    RAISE EXCEPTION 'studio Pixel budget cap exceeded' USING ERRCODE = 'P0001';
  END IF;

  UPDATE pixel_identity_test.studio_budget_accounts
  SET available_micros = available_micros - v_reserve,
      reserved_micros = reserved_micros + v_reserve
  WHERE budget_account_id = p_budget_account_id;

  INSERT INTO pixel_identity_test.tasks (
    requested_by_user_id, budget_account_id, idempotency_key,
    request_fingerprint, reserved_micros
  ) VALUES (
    p_verified_requester_id, p_budget_account_id, p_idempotency_key,
    p_request_fingerprint, v_reserve
  ) RETURNING task_id INTO v_task_id;

  RETURN v_task_id;
END;
$$;

REVOKE ALL ON FUNCTION pixel_identity_test.admit_task(uuid,text,text,text) FROM PUBLIC;
GRANT USAGE ON SCHEMA pixel_identity_test TO service_role;
GRANT EXECUTE ON FUNCTION pixel_identity_test.admit_task(uuid,text,text,text) TO service_role;
REVOKE ALL ON ALL TABLES IN SCHEMA pixel_identity_test FROM PUBLIC, anon, authenticated, service_role;
GRANT SELECT, INSERT, UPDATE ON pixel_identity_test.users,
  pixel_identity_test.studio_budget_accounts, pixel_identity_test.tasks TO service_role;
