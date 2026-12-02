-- PostgreSQL contract tests. Run only against the disposable PG17 service.
\set ON_ERROR_STOP on

INSERT INTO auth.users(id) VALUES
 ('00000000-0000-4000-8000-000000000001'),
 ('00000000-0000-4000-8000-000000000002');

INSERT INTO public.pixel_work_task_pricing(task_kind,reserve_micros) VALUES
 ('research',100),('repository_audit',250);

INSERT INTO public.pixel_work_budget_accounts(owner_id,available_micros,per_task_cap_micros,enabled) VALUES
 ('00000000-0000-4000-8000-000000000001',500,250,true),
 ('00000000-0000-4000-8000-000000000002',50,250,true);

-- First owner admission: all four durable records must commit together.
SET ROLE service_role;
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',false);
SELECT public.pixel_work_admit_task('research','idem-a-1','fingerprint-a-1','{"summary":"synthetic test"}'::jsonb);
RESET ROLE;

DO $$
BEGIN
  IF (SELECT count(*) FROM public.pixel_work_tasks) <> 1
     OR (SELECT count(*) FROM public.pixel_work_budget_reservations) <> 1
     OR (SELECT count(*) FROM public.pixel_work_budget_ledger) <> 1
     OR (SELECT count(*) FROM public.pixel_work_outbox) <> 1 THEN
    RAISE EXCEPTION 'atomic admission did not create exactly one task/reservation/ledger/outbox';
  END IF;
  IF (SELECT available_micros FROM public.pixel_work_budget_accounts WHERE owner_id='00000000-0000-4000-8000-000000000001') <> 400
     OR (SELECT reserved_micros FROM public.pixel_work_budget_accounts WHERE owner_id='00000000-0000-4000-8000-000000000001') <> 100 THEN
    RAISE EXCEPTION 'budget reservation arithmetic is incorrect';
  END IF;
END $$;

-- Same idempotency key + same fingerprint returns the original task.
SET ROLE service_role;
SELECT public.pixel_work_admit_task('research','idem-a-1','fingerprint-a-1','{"summary":"same request"}'::jsonb);
RESET ROLE;
DO $$
BEGIN
  IF (SELECT count(*) FROM public.pixel_work_tasks) <> 1
     OR (SELECT count(*) FROM public.pixel_work_budget_ledger) <> 1 THEN
    RAISE EXCEPTION 'idempotent replay created duplicate records';
  END IF;
END $$;

-- Same key + different fingerprint must fail without additional writes.
SET ROLE service_role;
DO $$
DECLARE failed boolean := false;
BEGIN
  PERFORM public.pixel_work_admit_task('research','idem-a-1','different-fingerprint','{"summary":"changed"}'::jsonb);
  EXCEPTION WHEN unique_violation THEN failed := true;
  IF NOT failed THEN RAISE EXCEPTION 'fingerprint mismatch was not rejected'; END IF;
END $$;
RESET ROLE;

-- Unknown/secret-bearing snapshots must fail closed.
SET ROLE service_role;
DO $$
DECLARE failed boolean := false;
BEGIN
  PERFORM public.pixel_work_admit_task('research','idem-secret','fingerprint-secret','{"authorization":"Bearer fake"}'::jsonb);
  EXCEPTION WHEN invalid_parameter_value THEN failed := true;
  IF NOT failed THEN RAISE EXCEPTION 'secret-bearing snapshot was accepted'; END IF;
END $$;
RESET ROLE;

-- Insufficient budget for owner B: no partial records.
SET ROLE service_role;
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',false);
DO $$
DECLARE failed boolean := false;
BEGIN
  PERFORM public.pixel_work_admit_task('research','idem-b-low','fingerprint-b-low','{"summary":"synthetic"}'::jsonb);
  EXCEPTION WHEN raise_exception THEN failed := true;
  IF NOT failed THEN RAISE EXCEPTION 'insufficient budget was not rejected'; END IF;
END $$;
RESET ROLE;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.pixel_work_tasks WHERE owner_id='00000000-0000-4000-8000-000000000002')
     OR EXISTS (SELECT 1 FROM public.pixel_work_budget_reservations WHERE owner_id='00000000-0000-4000-8000-000000000002') THEN
    RAISE EXCEPTION 'rejected low-budget admission left partial records';
  END IF;
END $$;

-- Inject an outbox failure; task, reservation, ledger and balance update must all roll back.
UPDATE public.pixel_work_budget_accounts
SET available_micros=500
WHERE owner_id='00000000-0000-4000-8000-000000000002';
SET ROLE service_role;
SELECT set_config('pixel_work.test_fail_outbox','on',false);
DO $$
DECLARE failed boolean := false;
BEGIN
  PERFORM public.pixel_work_admit_task('research','idem-b-rollback','fingerprint-b-rollback','{"summary":"rollback test"}'::jsonb);
  EXCEPTION WHEN raise_exception THEN failed := true;
  IF NOT failed THEN RAISE EXCEPTION 'outbox fault injection did not fail'; END IF;
END $$;
SELECT set_config('pixel_work.test_fail_outbox','off',false);
RESET ROLE;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM public.pixel_work_tasks WHERE idempotency_key='idem-b-rollback')
     OR EXISTS (SELECT 1 FROM public.pixel_work_budget_reservations r JOIN public.pixel_work_tasks t USING(task_id) WHERE t.idempotency_key='idem-b-rollback')
     OR EXISTS (SELECT 1 FROM public.pixel_work_budget_ledger WHERE idempotency_key='reserve:idem-b-rollback')
     OR EXISTS (SELECT 1 FROM public.pixel_work_outbox WHERE deduplication_key LIKE 'admitted:%' AND payload->>'task_id' IN (SELECT task_id::text FROM public.pixel_work_tasks WHERE idempotency_key='idem-b-rollback'))
     OR (SELECT available_micros FROM public.pixel_work_budget_accounts WHERE owner_id='00000000-0000-4000-8000-000000000002') <> 500 THEN
    RAISE EXCEPTION 'failed transaction was not fully rolled back';
  END IF;
END $$;

-- Owner isolation: owner B cannot see owner A's task; owner A can.
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',false);
DO $$
BEGIN
  IF (SELECT count(*) FROM public.pixel_work_tasks) <> 0 THEN
    RAISE EXCEPTION 'cross-owner task read was not isolated';
  END IF;
END $$;
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',false);
DO $$
BEGIN
  IF (SELECT count(*) FROM public.pixel_work_tasks) <> 1 THEN
    RAISE EXCEPTION 'owner cannot read own task';
  END IF;
END $$;

-- Authenticated clients cannot execute admission or write task records.
DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    PERFORM public.pixel_work_admit_task('research','client-call','client-call','{"summary":"not allowed"}'::jsonb);
  EXCEPTION WHEN insufficient_privilege THEN failed := true;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'authenticated role executed service-only admission'; END IF;
END $$;
DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    INSERT INTO public.pixel_work_tasks(owner_id,task_kind,idempotency_key,request_fingerprint,request_snapshot,reserved_micros)
    VALUES (auth.uid(),'research','client-insert','client-insert','{}',100);
  EXCEPTION WHEN insufficient_privilege THEN failed := true;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'authenticated role inserted task directly'; END IF;
END $$;
RESET ROLE;

-- Ledger rows are immutable, even if a privileged operator attempts mutation.
DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    UPDATE public.pixel_work_budget_ledger SET metadata='{"tampered":true}'::jsonb;
  EXCEPTION WHEN raise_exception THEN failed := true;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'ledger mutation was not blocked'; END IF;
END $$;

SELECT 'Pixel Work PostgreSQL contract tests passed' AS result;
