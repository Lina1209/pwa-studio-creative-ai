-- Synthetic PG17 contracts for the exact backend Pixel Work RPC shape.
-- Requires the API fixture and all earlier Pixel Work fixtures/contracts.
-- Never run against Supabase or production.
\set ON_ERROR_STOP on

INSERT INTO pixel_identity_test.users(user_id)
VALUES ('00000000-0000-4000-8000-000000000003')
ON CONFLICT DO NOTHING;

UPDATE pixel_identity_test.studio_budget_accounts
 SET available_micros=available_micros+1000000,
     per_task_cap_micros=1000, enabled=true
 WHERE budget_account_id='studio-pixel-operating-account';
UPDATE pixel_identity_test.quota_policy SET
 per_task_cap_micros=1000,user_daily_task_cap=1000,user_rolling_24h_task_cap=1000,
 global_daily_spend_cap_micros=1000000000,global_monthly_spend_cap_micros=1000000000,
 global_concurrency_cap=1000,queue_depth_cap=20
 WHERE singleton=true;
UPDATE pixel_identity_test.task_pricing SET reserve_micros=100,enabled=true
 WHERE task_kind='research';

SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);

DO $$
DECLARE
 v_payload jsonb := jsonb_build_object(
   'version',1,'key_id','pixel-v1',
   'nonce','MDAwMDAwMDAwMDAw',
   'ciphertext',repeat('A',44)
 );
 v_result jsonb;
 v_task_id uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1';
 v_before_available bigint;
 v_before_reserved bigint;
 v_before_tasks bigint;
 v_status jsonb;
BEGIN
 SELECT available_micros,reserved_micros INTO v_before_available,v_before_reserved
  FROM pixel_identity_test.studio_budget_accounts
  WHERE budget_account_id='studio-pixel-operating-account';
 SELECT count(*) INTO v_before_tasks FROM pixel_identity_test.tasks;

 v_result := pixel_identity_test.admit_pixel_work_task(
   v_task_id,'00000000-0000-4000-8000-000000000002',
   'studio-pixel-operating-account','pixel_work','research',
   'api-contract-user2-1',repeat('a',64),v_payload
 );
 IF v_result->>'outcome'<>'created' OR v_result->>'task_id'<>v_task_id::text
    OR v_result->>'status'<>'queued' THEN
   RAISE EXCEPTION 'API RPC did not return created task contract';
 END IF;
 IF NOT EXISTS (
   SELECT 1 FROM pixel_identity_test.tasks
   WHERE task_id=v_task_id
     AND requested_by_user_id='00000000-0000-4000-8000-000000000002'
     AND budget_account_id='studio-pixel-operating-account'
     AND agent_key='pixel_work' AND task_kind='research'
     AND payload_envelope=v_payload
 ) THEN RAISE EXCEPTION 'requester/account/encrypted payload was not stored correctly'; END IF;
 IF (SELECT available_micros FROM pixel_identity_test.studio_budget_accounts
     WHERE budget_account_id='studio-pixel-operating-account')<>v_before_available-100
 OR (SELECT reserved_micros FROM pixel_identity_test.studio_budget_accounts
     WHERE budget_account_id='studio-pixel-operating-account')<>v_before_reserved+100 THEN
   RAISE EXCEPTION 'studio budget reservation is not atomic';
 END IF;
 IF NOT EXISTS (SELECT 1 FROM pixel_identity_test.reservations
   WHERE task_id=v_task_id AND state='held' AND reserved_micros=100)
 OR NOT EXISTS (SELECT 1 FROM pixel_identity_test.budget_ledger
   WHERE task_id=v_task_id AND entry_type='hold' AND amount_micros=100)
 OR NOT EXISTS (SELECT 1 FROM pixel_identity_test.task_outbox
   WHERE task_id=v_task_id AND event_type='pixel.task.requested'
     AND payload=jsonb_build_object('task_id',v_task_id,'agent_key','pixel_work')) THEN
   RAISE EXCEPTION 'reservation, hold ledger, or minimal outbox event missing';
 END IF;
 IF (SELECT count(*) FROM pixel_identity_test.tasks)<>v_before_tasks+1 THEN
   RAISE EXCEPTION 'admission created an unexpected number of tasks';
 END IF;

 -- Same requester/key/fingerprint is an idempotent retry: no second debit or outbox.
 v_result := pixel_identity_test.admit_pixel_work_task(
   v_task_id,'00000000-0000-4000-8000-000000000002',
   'studio-pixel-operating-account','pixel_work','research',
   'api-contract-user2-1',repeat('a',64),v_payload
 );
 IF v_result->>'outcome'<>'duplicate' OR v_result->>'task_id'<>v_task_id::text THEN
   RAISE EXCEPTION 'identical API retry was not idempotent';
 END IF;
 IF (SELECT count(*) FROM pixel_identity_test.task_outbox WHERE task_id=v_task_id)<>1
 OR (SELECT count(*) FROM pixel_identity_test.budget_ledger WHERE task_id=v_task_id AND entry_type='hold')<>1 THEN
   RAISE EXCEPTION 'idempotent retry duplicated outbox or hold ledger';
 END IF;

 -- Reusing the key with another fingerprint is a conflict, not a second task.
 v_result := pixel_identity_test.admit_pixel_work_task(
   v_task_id,'00000000-0000-4000-8000-000000000002',
   'studio-pixel-operating-account','pixel_work','research',
   'api-contract-user2-1',repeat('b',64),v_payload
 );
 IF v_result->>'outcome'<>'conflict' THEN
   RAISE EXCEPTION 'changed request fingerprint was not rejected as conflict';
 END IF;

 -- Status is visible to the requester only and contains no prompt, ciphertext or ledger.
 v_status := pixel_identity_test.get_pixel_work_task_status(
   v_task_id,'00000000-0000-4000-8000-000000000002');
 IF v_status->>'found'<>'true' OR v_status->>'status'<>'queued'
    OR v_status->>'task_kind'<>'research' THEN
   RAISE EXCEPTION 'requester task status contract is invalid';
 END IF;
 IF v_status ? 'payload_envelope' OR v_status ? 'instruction' OR v_status ? 'ledger' THEN
   RAISE EXCEPTION 'task status exposed private payload or financial data';
 END IF;
 v_status := pixel_identity_test.get_pixel_work_task_status(
   v_task_id,'00000000-0000-4000-8000-000000000001');
 IF v_status->>'found'<>'false' THEN
   RAISE EXCEPTION 'another user could read this task status';
 END IF;

 -- Malformed encrypted payload and noncanonical account fail before any mutation.
 SELECT available_micros,reserved_micros INTO v_before_available,v_before_reserved
  FROM pixel_identity_test.studio_budget_accounts
  WHERE budget_account_id='studio-pixel-operating-account';
 SELECT count(*) INTO v_before_tasks FROM pixel_identity_test.tasks;
 BEGIN
   PERFORM pixel_identity_test.admit_pixel_work_task(
     'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa2',
     '00000000-0000-4000-8000-000000000001',
     'not-the-studio-account','pixel_work','research',
     'api-bad-account',repeat('c',64),v_payload);
   RAISE EXCEPTION 'noncanonical account unexpectedly admitted';
 EXCEPTION WHEN invalid_parameter_value THEN NULL;
 END;
 BEGIN
   PERFORM pixel_identity_test.admit_pixel_work_task(
     'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa3',
     '00000000-0000-4000-8000-000000000001',
     'studio-pixel-operating-account','pixel_work','research',
     'api-bad-envelope',repeat('d',64),
     jsonb_build_object('version',1,'key_id','pixel-v1','nonce','AAAA','ciphertext',repeat('A',44)));
   RAISE EXCEPTION 'malformed encrypted payload unexpectedly admitted';
 EXCEPTION WHEN invalid_parameter_value THEN NULL;
 END;
 IF (SELECT count(*) FROM pixel_identity_test.tasks)<>v_before_tasks
 OR (SELECT available_micros FROM pixel_identity_test.studio_budget_accounts
     WHERE budget_account_id='studio-pixel-operating-account')<>v_before_available
 OR (SELECT reserved_micros FROM pixel_identity_test.studio_budget_accounts
     WHERE budget_account_id='studio-pixel-operating-account')<>v_before_reserved THEN
   RAISE EXCEPTION 'rejected admission mutated task or budget state';
 END IF;
END $$;

-- A second synthetic user proves per-user daily quotas under the shared account lock.
UPDATE pixel_identity_test.quota_policy SET user_daily_task_cap=1,user_rolling_24h_task_cap=1,
 queue_depth_cap=20 WHERE singleton=true;
DO $$
DECLARE v_payload jsonb := jsonb_build_object(
 'version',1,'key_id','pixel-v1','nonce','MDAwMDAwMDAwMDAw','ciphertext',repeat('A',44));
 v_result jsonb;
 rejected boolean:=false;
BEGIN
 v_result := pixel_identity_test.admit_pixel_work_task(
  'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb1',
  '00000000-0000-4000-8000-000000000003',
  'studio-pixel-operating-account','pixel_work','research',
  'api-user3-first',repeat('e',64),v_payload);
 IF v_result->>'outcome'<>'created' THEN RAISE EXCEPTION 'first per-user task was not admitted'; END IF;
 BEGIN
  PERFORM pixel_identity_test.admit_pixel_work_task(
   'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbb2',
   '00000000-0000-4000-8000-000000000003',
   'studio-pixel-operating-account','pixel_work','research',
   'api-user3-second',repeat('f',64),v_payload);
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'per-user daily quota was not enforced'; END IF;
END $$;

-- Queue depth is also enforced atomically; the existing pending events fill this small test cap.
UPDATE pixel_identity_test.quota_policy SET user_daily_task_cap=1000,
 user_rolling_24h_task_cap=1000,queue_depth_cap=2 WHERE singleton=true;
DO $$
DECLARE v_payload jsonb := jsonb_build_object(
 'version',1,'key_id','pixel-v1','nonce','MDAwMDAwMDAwMDAw','ciphertext',repeat('A',44));
 rejected boolean:=false;
BEGIN
 BEGIN
  PERFORM pixel_identity_test.admit_pixel_work_task(
   'cccccccc-cccc-4ccc-8ccc-ccccccccccc1',
   '00000000-0000-4000-8000-000000000001',
   'studio-pixel-operating-account','pixel_work','research',
   'api-queue-full',repeat('1',64),v_payload);
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'queue depth cap was not enforced'; END IF;
END $$;

RESET ROLE;

-- Neither authenticated nor anon may invoke the service-only RPCs.
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.role','authenticated',false);
DO $$
DECLARE rejected boolean:=false;
BEGIN
 BEGIN
  PERFORM pixel_identity_test.get_pixel_work_task_status(
   'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaa1',
   '00000000-0000-4000-8000-000000000002');
 EXCEPTION WHEN insufficient_privilege THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'authenticated client invoked Pixel Work status RPC'; END IF;
END $$;
RESET ROLE;

SELECT 'Pixel Work API admission, encrypted payload, quota, idempotency and owner-status contracts passed' AS result;
