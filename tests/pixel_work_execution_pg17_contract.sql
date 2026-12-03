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
 lease_token uuid, lease_generation bigint, worker text, started boolean, checkpoint_id bigint, retry_checkpoint_id bigint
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
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
 'research','exec-success','exec-fp-4') AS success_task_id \gset
INSERT INTO execution_test_refs(key,task_id) VALUES('success',:'success_task_id'::uuid);

-- First task crosses the durable execution-start boundary exactly once.
SELECT * FROM pixel_identity_test.claim_next_task('exec-worker-a',30) \gset a_
INSERT INTO execution_test_refs(key,task_id,outbox_id,lease_token,lease_generation,worker)
VALUES('crash_lease',:'a_task_id'::uuid,:'a_outbox_id'::bigint,:'a_lease_token'::uuid,
 :'a_lease_generation'::bigint,'exec-worker-a');
SELECT * FROM pixel_identity_test.start_task_execution(
 :'a_outbox_id'::bigint,:'a_lease_token'::uuid,:'a_lease_generation'::bigint,'exec-worker-a') \gset start_
INSERT INTO execution_test_refs(key,task_id,started)
VALUES('started',:'start_task_id'::uuid,:'start_started'::boolean);
DO $$ BEGIN
 IF (SELECT task_id FROM execution_test_refs WHERE key='started') <>
    (SELECT task_id FROM execution_test_refs WHERE key='crash') THEN
  RAISE EXCEPTION 'execution start returned wrong task';
 END IF;
 IF (SELECT started FROM execution_test_refs WHERE key='started') IS DISTINCT FROM true THEN
  RAISE EXCEPTION 'first execution start was not admitted';
 END IF;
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
INSERT INTO execution_test_refs(key,task_id,started)
VALUES('duplicate_start',:'duplicate_task_id'::uuid,:'duplicate_started'::boolean);
DO $$ BEGIN
 IF (SELECT started FROM execution_test_refs WHERE key='duplicate_start') IS DISTINCT FROM false THEN
  RAISE EXCEPTION 'duplicate delivery started provider execution twice';
 END IF;
 IF (SELECT execution_idempotency_key FROM pixel_identity_test.tasks
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='crash')) <>
    'pixel-task:'||(SELECT task_id::text FROM execution_test_refs WHERE key='crash') THEN
  RAISE EXCEPTION 'provider idempotency key changed on duplicate delivery';
 END IF;
END $$;

-- Checkpoints are durable and idempotent; reusing a key with changed content is rejected.
SELECT pixel_identity_test.record_execution_checkpoint(
 :'a_outbox_id'::bigint,:'a_lease_token'::uuid,:'a_lease_generation'::bigint,
 'exec-worker-a','research-phase-1','{"phase":"search_started","cursor":"c1"}'::jsonb) AS checkpoint_id \gset
INSERT INTO execution_test_refs(key,task_id,checkpoint_id)
VALUES('checkpoint',:'a_task_id'::uuid,:'checkpoint_id'::bigint);
SELECT pixel_identity_test.record_execution_checkpoint(
 :'a_outbox_id'::bigint,:'a_lease_token'::uuid,:'a_lease_generation'::bigint,
 'exec-worker-a','research-phase-1','{"phase":"search_started","cursor":"c1"}'::jsonb) AS checkpoint_retry \gset
UPDATE execution_test_refs SET retry_checkpoint_id=:'checkpoint_retry'::bigint WHERE key='checkpoint';
DO $$ BEGIN
 IF (SELECT retry_checkpoint_id FROM execution_test_refs WHERE key='checkpoint') <>
    (SELECT checkpoint_id FROM execution_test_refs WHERE key='checkpoint') THEN
  RAISE EXCEPTION 'checkpoint retry created a duplicate checkpoint';
 END IF;
END $$;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.record_execution_checkpoint(
  (SELECT outbox_id FROM execution_test_refs WHERE key='crash_lease'),
  (SELECT lease_token FROM execution_test_refs WHERE key='crash_lease'),
  (SELECT lease_generation FROM execution_test_refs WHERE key='crash_lease'),
  'exec-worker-a','research-phase-1','{"phase":"different"}'::jsonb);
 EXCEPTION WHEN unique_violation THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'checkpoint key accepted conflicting payload'; END IF;
END $$;

-- Simulate crash after execution began but before provider outcome/ack: do not redeliver.
UPDATE pixel_identity_test.task_outbox SET lease_until=now()-interval '1 second'
 WHERE outbox_id=(SELECT outbox_id FROM execution_test_refs WHERE key='crash_lease');
SELECT * FROM pixel_identity_test.claim_next_task('exec-worker-b',30) \gset b_
INSERT INTO execution_test_refs(key,task_id,outbox_id,lease_token,lease_generation,worker)
VALUES('pending_cancel_lease',:'b_task_id'::uuid,:'b_outbox_id'::bigint,
 :'b_lease_token'::uuid,:'b_lease_generation'::bigint,'exec-worker-b');
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.record_execution_checkpoint(
  (SELECT outbox_id FROM execution_test_refs WHERE key='crash_lease'),
  (SELECT lease_token FROM execution_test_refs WHERE key='crash_lease'),
  (SELECT lease_generation FROM execution_test_refs WHERE key='crash_lease'),
  'exec-worker-a','late-checkpoint','{"phase":"late"}'::jsonb);
 EXCEPTION WHEN object_not_in_prerequisite_state THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'stale worker wrote a checkpoint after lease expiry'; END IF;
END $$;
DO $$ BEGIN
 IF (SELECT task_id FROM execution_test_refs WHERE key='pending_cancel_lease') <>
    (SELECT task_id FROM execution_test_refs WHERE key='pending_cancel') THEN
  RAISE EXCEPTION 'started task was redelivered after lease expiry';
 END IF;
 IF (SELECT execution_state FROM pixel_identity_test.tasks
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='crash')) <> 'provider_unknown' THEN
  RAISE EXCEPTION 'crashed execution was not quarantined as provider_unknown';
 END IF;
 IF (SELECT state FROM pixel_identity_test.reservations
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='crash')) <> 'reconciliation_required' THEN
  RAISE EXCEPTION 'crashed execution reservation was not retained for reconciliation';
 END IF;
 IF (SELECT state FROM pixel_identity_test.task_outbox
     WHERE outbox_id=(SELECT outbox_id FROM execution_test_refs WHERE key='crash_lease')) <> 'dead_letter' THEN
  RAISE EXCEPTION 'uncertain execution was not quarantined from normal delivery';
 END IF;
 IF (SELECT count(*) FROM pixel_identity_test.execution_checkpoints
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='crash')) <> 1 THEN
  RAISE EXCEPTION 'durable execution checkpoint missing after simulated crash';
 END IF;
END $$;

-- Cancellation before execution safely releases the hold and closes the queued event.
SELECT pixel_identity_test.request_task_cancel(
 (SELECT task_id FROM execution_test_refs WHERE key='pending_cancel'));
DO $$ BEGIN
 IF (SELECT execution_state FROM pixel_identity_test.tasks
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='pending_cancel')) <> 'cancelled' THEN
  RAISE EXCEPTION 'pre-execution cancellation did not cancel task';
 END IF;
 IF (SELECT state FROM pixel_identity_test.reservations
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='pending_cancel')) <> 'released' THEN
  RAISE EXCEPTION 'pre-execution cancellation did not release hold';
 END IF;
 IF (SELECT state FROM pixel_identity_test.task_outbox
     WHERE outbox_id=(SELECT outbox_id FROM execution_test_refs WHERE key='pending_cancel_lease')) <> 'delivered' THEN
  RAISE EXCEPTION 'pre-execution cancellation did not close outbox event';
 END IF;
END $$;

-- Cancellation after execution start is cooperative; it must not release an uncertain hold.
SELECT * FROM pixel_identity_test.claim_next_task('exec-worker-c',30) \gset c_
INSERT INTO execution_test_refs(key,task_id,outbox_id,lease_token,lease_generation,worker)
VALUES('running_cancel_lease',:'c_task_id'::uuid,:'c_outbox_id'::bigint,
 :'c_lease_token'::uuid,:'c_lease_generation'::bigint,'exec-worker-c');
SELECT * FROM pixel_identity_test.start_task_execution(
 :'c_outbox_id'::bigint,:'c_lease_token'::uuid,:'c_lease_generation'::bigint,'exec-worker-c');
SELECT pixel_identity_test.request_task_cancel(
 (SELECT task_id FROM execution_test_refs WHERE key='running_cancel'));
SELECT * FROM pixel_identity_test.get_execution_control(
 :'c_outbox_id'::bigint,:'c_lease_token'::uuid,:'c_lease_generation'::bigint,'exec-worker-c') \gset control_
UPDATE execution_test_refs SET started=:'control_cancel_requested'::boolean WHERE key='running_cancel_lease';
DO $$ BEGIN
 IF (SELECT started FROM execution_test_refs WHERE key='running_cancel_lease') IS DISTINCT FROM true THEN
  RAISE EXCEPTION 'worker could not observe cooperative cancellation request';
 END IF;
 IF (SELECT execution_state FROM pixel_identity_test.tasks
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='running_cancel')) <> 'executing' THEN
  RAISE EXCEPTION 'running task was prematurely marked cancelled';
 END IF;
 IF (SELECT state FROM pixel_identity_test.reservations
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='running_cancel')) <> 'held' THEN
  RAISE EXCEPTION 'running task hold was released before provider outcome';
 END IF;
END $$;
-- A running task cannot use the pre-execution release path, even after cancellation is requested.
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.release_task(
  (SELECT task_id FROM execution_test_refs WHERE key='running_cancel'),'unsafe_running_release');
 EXCEPTION WHEN check_violation THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'running task reservation was released through pre-execution path'; END IF;
END $$;
-- Provider confirms cancellation after doing partial work: settle actual cost, then acknowledge.
SELECT pixel_identity_test.settle_cancelled_task(
 :'c_outbox_id'::bigint,:'c_lease_token'::uuid,:'c_lease_generation'::bigint,'exec-worker-c',
 'synthetic-provider','exec-cancel-usage',40);
SELECT pixel_identity_test.acknowledge_task(
 :'c_outbox_id'::bigint,:'c_lease_token'::uuid,:'c_lease_generation'::bigint,'exec-worker-c');
DO $$ BEGIN
 IF (SELECT execution_state FROM pixel_identity_test.tasks
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='running_cancel')) <> 'cancelled' THEN
  RAISE EXCEPTION 'confirmed cooperative cancellation did not reach cancelled terminal state';
 END IF;
 IF (SELECT state FROM pixel_identity_test.reservations
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='running_cancel')) <> 'settled' THEN
  RAISE EXCEPTION 'cancelled execution did not settle actual provider cost';
 END IF;
 IF (SELECT actual_cost_micros FROM pixel_identity_test.provider_usage
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='running_cancel')) <> 40 THEN
  RAISE EXCEPTION 'partial provider cost was not recorded for cancelled task';
 END IF;
 IF (SELECT state FROM pixel_identity_test.task_outbox
     WHERE outbox_id=(SELECT outbox_id FROM execution_test_refs WHERE key='running_cancel_lease')) <> 'delivered' THEN
  RAISE EXCEPTION 'settled cancellation was not acknowledged';
 END IF;
END $$;

-- The next independent task is claimed after the cancellation event is durably closed.
SELECT * FROM pixel_identity_test.claim_next_task('exec-worker-d',30) \gset d_
INSERT INTO execution_test_refs(key,task_id,outbox_id,lease_token,lease_generation,worker)
VALUES('success_lease',:'d_task_id'::uuid,:'d_outbox_id'::bigint,:'d_lease_token'::uuid,
 :'d_lease_generation'::bigint,'exec-worker-d');

-- The next independent task may execute normally and closes only after actual-cost settlement.
SELECT * FROM pixel_identity_test.start_task_execution(
 :'d_outbox_id'::bigint,:'d_lease_token'::uuid,:'d_lease_generation'::bigint,'exec-worker-d');
SELECT pixel_identity_test.settle_executed_task(
 :'d_outbox_id'::bigint,:'d_lease_token'::uuid,:'d_lease_generation'::bigint,'exec-worker-d',
 'synthetic-provider','exec-success-usage',60);
SELECT pixel_identity_test.acknowledge_task(
 :'d_outbox_id'::bigint,:'d_lease_token'::uuid,:'d_lease_generation'::bigint,'exec-worker-d');
DO $$ BEGIN
 IF (SELECT execution_state FROM pixel_identity_test.tasks
     WHERE task_id=(SELECT task_id FROM execution_test_refs WHERE key='success')) <> 'completed' THEN
  RAISE EXCEPTION 'settlement did not advance durable execution state to completed';
 END IF;
 IF (SELECT state FROM pixel_identity_test.task_outbox
     WHERE outbox_id=(SELECT outbox_id FROM execution_test_refs WHERE key='success_lease')) <> 'delivered' THEN
  RAISE EXCEPTION 'successfully settled execution was not acknowledged';
 END IF;
END $$;
RESET ROLE;

SELECT 'Pixel Work durable execution, checkpoint, cancellation and crash quarantine contracts passed' AS result;
