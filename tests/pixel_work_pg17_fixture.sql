-- Disposable PostgreSQL 17 fixture for Pixel Work contract tests only.
-- Never apply this file to Supabase or any production database.

DO $$ BEGIN CREATE ROLE anon NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE authenticated NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE service_role NOLOGIN BYPASSRLS; EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE SCHEMA IF NOT EXISTS auth;
CREATE TABLE IF NOT EXISTS auth.users (id uuid PRIMARY KEY);

CREATE OR REPLACE FUNCTION auth.uid()
RETURNS uuid
LANGUAGE sql
STABLE
AS $$
  SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid
$$;
GRANT USAGE ON SCHEMA auth TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION auth.uid() TO authenticated, service_role;

-- Minimal synthetic mirror of the confirmed live creative-context relations.
-- Column names/types/defaults/FKs are taken from a read-only catalog snapshot.
-- This is intentionally a test fixture, not a production migration.
CREATE TABLE public.projects (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES auth.users(id),
  title text NOT NULL,
  description text,
  project_type text DEFAULT 'video',
  status text DEFAULT 'draft',
  settings jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.scenes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  project_id uuid NOT NULL REFERENCES public.projects(id),
  owner_id uuid NOT NULL REFERENCES auth.users(id),
  title text,
  scene_number integer NOT NULL DEFAULT 1,
  script text,
  visual_prompt text,
  duration_seconds integer DEFAULT 10,
  settings jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.media_assets (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES auth.users(id),
  project_id uuid REFERENCES public.projects(id),
  file_name text NOT NULL,
  file_type text,
  storage_path text,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.scenes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.media_assets ENABLE ROW LEVEL SECURITY;
CREATE POLICY projects_owner_select ON public.projects
  FOR SELECT TO authenticated USING (owner_id = auth.uid());
CREATE POLICY scenes_owner_select ON public.scenes
  FOR SELECT TO authenticated USING (owner_id = auth.uid());
CREATE POLICY media_assets_owner_select ON public.media_assets
  FOR SELECT TO authenticated USING (owner_id = auth.uid());
GRANT SELECT ON public.projects, public.scenes, public.media_assets TO authenticated, service_role;

CREATE TABLE public.pixel_work_budget_accounts (
  account_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES auth.users(id),
  agent_key text NOT NULL DEFAULT 'pixel_work' CHECK (agent_key = 'pixel_work'),
  currency text NOT NULL DEFAULT 'USD' CHECK (currency = 'USD'),
  available_micros bigint NOT NULL CHECK (available_micros >= 0),
  reserved_micros bigint NOT NULL DEFAULT 0 CHECK (reserved_micros >= 0),
  per_task_cap_micros bigint NOT NULL CHECK (per_task_cap_micros >= 0),
  enabled boolean NOT NULL DEFAULT false,
  UNIQUE (owner_id, agent_key)
);

CREATE TABLE public.pixel_work_task_pricing (
  task_kind text PRIMARY KEY CHECK (task_kind IN ('research','repository_audit','code_review','document')),
  reserve_micros bigint NOT NULL CHECK (reserve_micros > 0),
  enabled boolean NOT NULL DEFAULT true
);

CREATE TABLE public.pixel_work_tasks (
  task_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id uuid NOT NULL REFERENCES auth.users(id),
  agent_key text NOT NULL DEFAULT 'pixel_work' CHECK (agent_key = 'pixel_work'),
  task_kind text NOT NULL CHECK (task_kind IN ('research','repository_audit','code_review','document')),
  status text NOT NULL DEFAULT 'admitted' CHECK (status IN ('admitted','cancelled_before_start','rejected','reconciliation_required')),
  idempotency_key text NOT NULL,
  request_fingerprint text NOT NULL,
  request_snapshot jsonb NOT NULL CHECK (jsonb_typeof(request_snapshot) = 'object'),
  reserved_micros bigint NOT NULL CHECK (reserved_micros > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner_id, agent_key, idempotency_key)
);

CREATE TABLE public.pixel_work_budget_reservations (
  reservation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id uuid NOT NULL UNIQUE REFERENCES public.pixel_work_tasks(task_id),
  account_id uuid NOT NULL REFERENCES public.pixel_work_budget_accounts(account_id),
  owner_id uuid NOT NULL REFERENCES auth.users(id),
  amount_micros bigint NOT NULL CHECK (amount_micros > 0),
  state text NOT NULL DEFAULT 'active' CHECK (state IN ('active','released','captured')),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE public.pixel_work_budget_ledger (
  ledger_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  account_id uuid NOT NULL REFERENCES public.pixel_work_budget_accounts(account_id),
  owner_id uuid NOT NULL REFERENCES auth.users(id),
  task_id uuid NOT NULL REFERENCES public.pixel_work_tasks(task_id),
  event_type text NOT NULL CHECK (event_type IN ('reserve','release','capture','adjustment')),
  available_delta_micros bigint NOT NULL,
  reserved_delta_micros bigint NOT NULL,
  idempotency_key text NOT NULL,
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (account_id, idempotency_key)
);

CREATE TABLE public.pixel_work_outbox (
  outbox_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  task_id uuid NOT NULL UNIQUE REFERENCES public.pixel_work_tasks(task_id),
  event_type text NOT NULL CHECK (event_type = 'pixel_work.task_admitted'),
  payload jsonb NOT NULL,
  deduplication_key text NOT NULL UNIQUE,
  created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.pixel_work_budget_accounts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pixel_work_task_pricing ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pixel_work_tasks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pixel_work_budget_reservations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pixel_work_budget_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.pixel_work_outbox ENABLE ROW LEVEL SECURITY;

CREATE POLICY pixel_work_tasks_owner_read
ON public.pixel_work_tasks
FOR SELECT TO authenticated
USING (owner_id = auth.uid());

GRANT USAGE ON SCHEMA public TO authenticated, service_role;
GRANT SELECT ON public.pixel_work_tasks TO authenticated;
REVOKE ALL ON public.pixel_work_budget_accounts,
  public.pixel_work_task_pricing,
  public.pixel_work_budget_reservations,
  public.pixel_work_budget_ledger,
  public.pixel_work_outbox
FROM PUBLIC, anon, authenticated;

CREATE OR REPLACE FUNCTION public.pixel_work_reject_ledger_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION 'pixel_work_budget_ledger is append-only';
END;
$$;
CREATE TRIGGER pixel_work_ledger_append_only
BEFORE UPDATE OR DELETE ON public.pixel_work_budget_ledger
FOR EACH ROW EXECUTE FUNCTION public.pixel_work_reject_ledger_mutation();

-- Test-only fault injection. This trigger is not production code.
CREATE OR REPLACE FUNCTION public.pixel_work_test_fail_outbox()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF current_setting('pixel_work.test_fail_outbox', true) = 'on' THEN
    RAISE EXCEPTION 'test-only outbox fault injection';
  END IF;
  RETURN NEW;
END;
$$;
CREATE TRIGGER pixel_work_test_outbox_failure
BEFORE INSERT ON public.pixel_work_outbox
FOR EACH ROW EXECUTE FUNCTION public.pixel_work_test_fail_outbox();

CREATE OR REPLACE FUNCTION public.pixel_work_admit_task(
  p_task_kind text,
  p_idempotency_key text,
  p_request_fingerprint text,
  p_request_snapshot jsonb
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public, auth
AS $$
DECLARE
  v_owner_id uuid := auth.uid();
  v_existing public.pixel_work_tasks%ROWTYPE;
  v_account public.pixel_work_budget_accounts%ROWTYPE;
  v_price bigint;
  v_task_id uuid;
  v_reservation_id uuid;
  v_secret_key text;
BEGIN
  IF v_owner_id IS NULL THEN
    RAISE EXCEPTION 'verified owner claim required' USING ERRCODE = '28000';
  END IF;
  IF p_task_kind IS NULL OR length(p_task_kind) > 64 THEN
    RAISE EXCEPTION 'invalid task kind' USING ERRCODE = '22023';
  END IF;
  IF p_idempotency_key IS NULL OR length(trim(p_idempotency_key)) = 0 OR length(p_idempotency_key) > 128 THEN
    RAISE EXCEPTION 'invalid idempotency key' USING ERRCODE = '22023';
  END IF;
  IF p_request_fingerprint IS NULL OR length(trim(p_request_fingerprint)) = 0 OR length(p_request_fingerprint) > 128 THEN
    RAISE EXCEPTION 'invalid request fingerprint' USING ERRCODE = '22023';
  END IF;
  IF p_request_snapshot IS NULL OR jsonb_typeof(p_request_snapshot) <> 'object' THEN
    RAISE EXCEPTION 'request snapshot must be a JSON object' USING ERRCODE = '22023';
  END IF;

  SELECT k.key INTO v_secret_key
  FROM jsonb_object_keys(p_request_snapshot) AS k(key)
  WHERE lower(k.key) ~ '(api.?key|authorization|password|secret|access.?token|refresh.?token)'
  LIMIT 1;
  IF v_secret_key IS NOT NULL THEN
    RAISE EXCEPTION 'secret-like field is not allowed in task snapshot' USING ERRCODE = '22023';
  END IF;

  SELECT reserve_micros INTO v_price
  FROM public.pixel_work_task_pricing
  WHERE task_kind = p_task_kind AND enabled = true;
  IF v_price IS NULL THEN
    RAISE EXCEPTION 'task kind or server pricing is unavailable' USING ERRCODE = '22023';
  END IF;

  SELECT * INTO v_account
  FROM public.pixel_work_budget_accounts
  WHERE owner_id = v_owner_id AND agent_key = 'pixel_work'
  FOR UPDATE;
  IF NOT FOUND OR NOT v_account.enabled THEN
    RAISE EXCEPTION 'Pixel Work budget is disabled or missing' USING ERRCODE = 'P0001';
  END IF;

  SELECT * INTO v_existing
  FROM public.pixel_work_tasks
  WHERE owner_id = v_owner_id AND agent_key = 'pixel_work' AND idempotency_key = p_idempotency_key;
  IF FOUND THEN
    IF v_existing.request_fingerprint <> p_request_fingerprint THEN
      RAISE EXCEPTION 'idempotency key reused with a different fingerprint' USING ERRCODE = '23505';
    END IF;
    RETURN v_existing.task_id;
  END IF;

  IF v_price > v_account.per_task_cap_micros OR v_account.available_micros < v_price THEN
    RAISE EXCEPTION 'Pixel Work budget limit exceeded' USING ERRCODE = 'P0001';
  END IF;

  UPDATE public.pixel_work_budget_accounts
  SET available_micros = available_micros - v_price,
      reserved_micros = reserved_micros + v_price
  WHERE account_id = v_account.account_id;

  INSERT INTO public.pixel_work_tasks
    (owner_id, task_kind, idempotency_key, request_fingerprint, request_snapshot, reserved_micros)
  VALUES
    (v_owner_id, p_task_kind, p_idempotency_key, p_request_fingerprint, p_request_snapshot, v_price)
  RETURNING task_id INTO v_task_id;

  INSERT INTO public.pixel_work_budget_reservations
    (task_id, account_id, owner_id, amount_micros)
  VALUES
    (v_task_id, v_account.account_id, v_owner_id, v_price)
  RETURNING reservation_id INTO v_reservation_id;

  INSERT INTO public.pixel_work_budget_ledger
    (account_id, owner_id, task_id, event_type, available_delta_micros, reserved_delta_micros, idempotency_key, metadata)
  VALUES
    (v_account.account_id, v_owner_id, v_task_id, 'reserve', -v_price, v_price,
     'reserve:' || p_idempotency_key, jsonb_build_object('reservation_id', v_reservation_id));

  INSERT INTO public.pixel_work_outbox
    (task_id, event_type, payload, deduplication_key)
  VALUES
    (v_task_id, 'pixel_work.task_admitted',
     jsonb_build_object('task_id', v_task_id, 'agent_key', 'pixel_work'),
     'admitted:' || v_task_id::text);

  RETURN v_task_id;
END;
$$;

REVOKE ALL ON FUNCTION public.pixel_work_admit_task(text,text,text,jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.pixel_work_admit_task(text,text,text,jsonb) TO service_role;
