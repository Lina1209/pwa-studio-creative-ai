-- Synthetic PG17 durable execution, checkpoint, cancellation and crash quarantine contracts.
\set ON_ERROR_STOP on

UPDATE pixel_identity_test.task_outbox SET state='delivered',
 lease_token=NULL,lease_owner=NULL,lease_until=NULL;
UPDATE pixel_identity_test.studio_budget_accounts
 SET available_micros=available_micros+5000
 WHERE budget_account_id='studio-pixel-operating-account';
UPDATE pixel_identity_test.quota_policy SET
 user_daily_task_cap=100,user_rolling_24h_task_cap=100,
 global_daily_spend_cap_micros=50000,global_monthly_spend_cap_micros=100000,
 global_concurrency_cap=30,queue_depth_cap=10;

CREATE TEMP TABLE execution_test_refs (
 key text PRIMARY KEY, task_id uuid NOT NULL, outbox_id bigint,
 lease_token uuid, lease_generation bigint, worker text
);
GRANT SELECT,INSERT,UPDATE ON execution_test_refs TO service_role;

SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
 'research','exec-crash-1','exec-fp-1') AS crash_task_id \gset
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
 'research','exec-cancel-pending','exec-fp-2') AS pending_cancel_task_id \gset
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
 'research','exec-cancel-running','exec-fp-3') AS running_cancel_task_id \gset
INSERT INTO execution_test_refs(key,task_id) VALUES
 ('crash',:'crash_task_id'::uuid),('pending_cancel',:'pending_cancel_task_id'::uuid),
 ('running_cancel',:'running_cancel_task_id'::uuid);

-- First task crosses the durable execution-start boundary exactly once.
SELECT * FROM pixel_identity_test.claim_next_task('exec-worker-a',30) \gset a_
INSERT INTO execution_test_refs(key,task_id,outbox_id,lease_token,lease_generation,worker)
VALUES('crash_lease',:'a_task_id'::uuid,:'a_outbox_id'::bigint,:'a_lease_token'::uuid,
 :'a_lease_generation'::bigint,'exec-worker-a');
SELECT * FROM pixel_identity_test.start_task_execution(
 :'a_outbox_id'::bigint,:'a_lease_token'::uuid,:'a_lease_generation'::bigint,'exec-worker-a') \gset start_
INSERT INTO execution_test_refs(key,task_id) VALUES('started',:'start_task_id'::uuid);
DO $$ BEGIN
 IF (SELECT task_id FROM execution_test_refs WHERE key='started') <>
    (SELECT task_id FROM execution_test_refs WHERE key='crash') THEN
  RAISE EXCEPTION 'execution start returned wrong task';
 END IF;
END $$;
DO $$ BEGIN
 IF (SELECT execution_state FROM pixel_identity_test.tasks
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='crash')) <> 'executing'
 OR (SELECT execution_idempotency_key FROM pixel_identity_test.tasks
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='crash')) <>
    'pixel-task:'||(SELECT task_id::text FROM execution_test_refs WHERE key='crash') THEN
  RAISE EXCEPTION 'durable execution state or provider idempotency key missing';
 END IF;
END $$;
-- Duplicate delivery cannot start the provider a second time and returns the same key.
SELECT * FROM pixel_identity_test.start_task_execution(
 :'a_outbox_id'::bigint,:'a_lease_token'::uuid,:'a_lease_generation'::bigint,'exec-worker-a') \gset duplicate_
INSERT INTO execution_test_refs(key,task_id) VALUES('duplicate_start',:'duplicate_task_id'::uuid);
DO $$ BEGIN
 IF :'duplicate_started'::boolean IS DISTINCT FROM false THEN
  RAISE EXCEPTION 'duplicate delivery started provider execution twice';
 END IF;
END $$;
