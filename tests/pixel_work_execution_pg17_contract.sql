-- Synthetic PG17 durable execution, checkpoint, cancellation and crash quarantine contracts.
\set ON_ERROR_STOP on

UPDATE pixel_identity_test.tasks SET status='completed'
 WHERE execution_state IN ('queued','completed','cancelled');
UPDATE pixel_identity_test.task_outbox SET state='delivered',
 lease_token=NULL,lease_owner=NULL,lease_until=NULL;
UPDATE pixel_identity_test.studio_budget_accounts
 SET available_micros=available_micros+5000
 WHERE budget_account_id='studio-pixel-operating-account';
UPDATE pixel_identity_test.quota_policy SET
 user_daily_task_cap=100,user_rolling_24h_task_cap=100,
 global_daily_spend_cap_micros=50000,global_monthly_spend_cap_micros=100000,
 global_concurrency_cap=30,queue_depth_cap=10;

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

-- First task crosses the durable execution-start boundary exactly once.
SELECT * FROM pixel_identity_test.claim_next_task('exec-worker-a',30) \gset a_
SELECT * FROM pixel_identity_test.start_task_execution(
 :'a_outbox_id'::bigint,:'a_lease_token'::uuid,:'a_lease_generation'::bigint,'exec-worker-a') \gset start_
DO $$ BEGIN
 IF :'start_started'::boolean IS DISTINCT FROM true THEN RAISE EXCEPTION 'first execution start was not admitted'; END IF;
 IF :'start_task_id'::uuid IS DISTINCT FROM :'crash_task_id'::uuid THEN RAISE EXCEPTION 'execution start returned wrong task'; END IF;
END $$;
