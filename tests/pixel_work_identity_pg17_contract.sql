-- Trusted requester/account identity tests; run only after pixel_work_identity_pg17_fixture.sql.
\set ON_ERROR_STOP on

INSERT INTO pixel_identity_test.users(user_id) VALUES
 ('00000000-0000-4000-8000-000000000001'),
 ('00000000-0000-4000-8000-000000000002');

INSERT INTO pixel_identity_test.studio_budget_accounts(
 budget_account_id, available_micros, per_task_cap_micros, enabled
) VALUES ('studio-pixel-operating-account', 500, 250, true);

-- Simulate the trusted backend service-role call after JWT verification.
SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);
SELECT pixel_identity_test.admit_task(
 '00000000-0000-4000-8000-000000000001',
 'studio-pixel-operating-account',
 'verified-request-a-1',
 'fingerprint-a-1'
);
RESET ROLE;

DO $$
BEGIN
 IF (SELECT count(*) FROM pixel_identity_test.tasks) <> 1 THEN
   RAISE EXCEPTION 'expected exactly one Pixel task';
 END IF;
 IF NOT EXISTS (
   SELECT 1 FROM pixel_identity_test.tasks
   WHERE requested_by_user_id='00000000-0000-4000-8000-000000000001'
     AND budget_account_id='studio-pixel-operating-account'
     AND agent_key='pixel_work'
 ) THEN
   RAISE EXCEPTION 'requester and studio budget account were not persisted separately';
 END IF;
 IF (SELECT available_micros FROM pixel_identity_test.studio_budget_accounts
     WHERE budget_account_id='studio-pixel-operating-account') <> 400
 OR (SELECT reserved_micros FROM pixel_identity_test.studio_budget_accounts
     WHERE budget_account_id='studio-pixel-operating-account') <> 100 THEN
   RAISE EXCEPTION 'studio operating account reservation is incorrect';
 END IF;
END $$;

-- Idempotent retry by the same requester returns the same task and does not debit twice.
SET ROLE service_role;
SELECT pixel_identity_test.admit_task(
 '00000000-0000-4000-8000-000000000001',
 'studio-pixel-operating-account',
 'verified-request-a-1',
 'fingerprint-a-1'
);
RESET ROLE;
DO $$
BEGIN
 IF (SELECT count(*) FROM pixel_identity_test.tasks) <> 1
 OR (SELECT available_micros FROM pixel_identity_test.studio_budget_accounts
     WHERE budget_account_id='studio-pixel-operating-account') <> 400 THEN
   RAISE EXCEPTION 'idempotent retry duplicated task or reservation';
 END IF;
END $$;

-- A client cannot invoke the service-only function directly.
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.role','authenticated',false);
DO $$
DECLARE rejected boolean := false;
BEGIN
 BEGIN
  PERFORM pixel_identity_test.admit_task(
   '00000000-0000-4000-8000-000000000002',
   'studio-pixel-operating-account','client-forged','client-forged'
  );
 EXCEPTION WHEN insufficient_privilege THEN rejected := true;
 END;
 IF NOT rejected THEN RAISE EXCEPTION 'authenticated client invoked service-only admission'; END IF;
END $$;
RESET ROLE;

-- Service role cannot select another account, even if a caller supplies one.
SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);
DO $$
DECLARE rejected boolean := false;
BEGIN
 BEGIN
  PERFORM pixel_identity_test.admit_task(
   '00000000-0000-4000-8000-000000000002',
   'attacker-controlled-account','forged-account','fingerprint'
  );
 EXCEPTION WHEN invalid_parameter_value THEN rejected := true;
 END;
 IF NOT rejected THEN RAISE EXCEPTION 'non-canonical budget account was accepted'; END IF;
END $$;

-- Missing requester is rejected before any financial mutation.
DO $$
DECLARE rejected boolean := false;
BEGIN
 BEGIN
  PERFORM pixel_identity_test.admit_task(
   NULL,'studio-pixel-operating-account','missing-requester','fingerprint'
  );
 EXCEPTION WHEN invalid_authorization_specification THEN rejected := true;
 END;
 IF NOT rejected THEN RAISE EXCEPTION 'missing verified requester was accepted'; END IF;
END $$;
RESET ROLE;

SELECT 'Pixel Work trusted identity handoff contracts passed' AS result;
