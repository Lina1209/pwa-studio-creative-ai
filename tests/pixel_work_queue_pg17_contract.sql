-- Synthetic PG17 queue lease, fencing, retry and crash recovery contracts.
\set ON_ERROR_STOP on

-- Isolate this phase from earlier synthetic contracts and seed a deterministic queue budget.
UPDATE pixel_identity_test.tasks SET status='completed';
UPDATE pixel_identity_test.task_outbox SET state='delivered',
  lease_token=NULL,lease_owner=NULL,lease_until=NULL;
UPDATE pixel_identity_test.studio_budget_accounts
 SET available_micros=available_micros+2000
 WHERE budget_account_id='studio-pixel-operating-account';
UPDATE pixel_identity_test.quota_policy SET
 user_daily_task_cap=50,user_rolling_24h_task_cap=50,
 global_daily_spend_cap_micros=10000,global_monthly_spend_cap_micros=20000,
 global_concurrency_cap=20,queue_depth_cap=2;

SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
 'research','queue-lease-1','queue-fp-1') AS lease_task_id \gset
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
 'research','queue-retry-1','queue-fp-2') AS retry_task_id \gset
-- An idempotent retry remains valid at full queue depth and creates no duplicate event.
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
 'research','queue-lease-1','queue-fp-1');
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.admit_task_with_ledger(
  '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
  'research','queue-overflow-1','queue-fp-overflow');
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'queue depth cap did not reject a new task'; END IF;
END $$;

-- Two workers claim different rows. Lease tokens and generations fence stale workers.
SELECT * FROM pixel_identity_test.claim_next_task('worker-a',30) \gset a_
SELECT * FROM pixel_identity_test.claim_next_task('worker-b',30) \gset b_
DO $$ BEGIN
 IF :'a_task_id' = :'b_task_id' THEN RAISE EXCEPTION 'two workers claimed the same task'; END IF;
 IF :'a_attempts'::integer <> 1 OR :'b_attempts'::integer <> 1 THEN RAISE EXCEPTION 'first claim attempt counter incorrect'; END IF;
END $$;
SELECT pixel_identity_test.heartbeat_task_lease(
 :'a_outbox_id'::bigint, :'a_lease_token'::uuid, :'a_lease_generation'::bigint,'worker-a',45);
-- Simulate worker A crashing: lease expires, worker C reclaims with a new fencing token.
UPDATE pixel_identity_test.task_outbox SET lease_until=now()-interval '1 second'
 WHERE outbox_id=:'a_outbox_id'::bigint;
SELECT * FROM pixel_identity_test.claim_next_task('worker-c',30) \gset c_
DO $$ BEGIN
 IF :'c_outbox_id'::bigint <> :'a_outbox_id'::bigint THEN RAISE EXCEPTION 'expired lease was not reclaimed'; END IF;
 IF :'c_attempts'::integer <> 2 OR :'c_lease_generation'::bigint <> :'a_lease_generation'::bigint+1 THEN
  RAISE EXCEPTION 'reclaimed lease did not advance attempt and fencing generation';
 END IF;
 IF :'c_lease_token'::uuid = :'a_lease_token'::uuid THEN RAISE EXCEPTION 'reclaimed lease reused stale token'; END IF;
END $$;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.acknowledge_task(
  :'a_outbox_id'::bigint,:'a_lease_token'::uuid,:'a_lease_generation'::bigint,'worker-a');
 EXCEPTION WHEN object_not_in_prerequisite_state THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'stale worker acknowledged a reclaimed lease'; END IF;
END $$;
SELECT pixel_identity_test.acknowledge_task(
 :'c_outbox_id'::bigint,:'c_lease_token'::uuid,:'c_lease_generation'::bigint,'worker-c');

-- Retry is delayed/requeued; reaching max_attempts moves the event to dead_letter.
SELECT pixel_identity_test.retry_task(
 :'b_outbox_id'::bigint,:'b_lease_token'::uuid,:'b_lease_generation'::bigint,'worker-b',0);
UPDATE pixel_identity_test.task_outbox SET max_attempts=2 WHERE outbox_id=:'b_outbox_id'::bigint;
SELECT * FROM pixel_identity_test.claim_next_task('worker-d',30) \gset d_
DO $$ BEGIN
 IF :'d_outbox_id'::bigint <> :'b_outbox_id'::bigint OR :'d_attempts'::integer <> 2 THEN
  RAISE EXCEPTION 'retry did not increment the attempt count';
 END IF;
END $$;
SELECT pixel_identity_test.retry_task(
 :'d_outbox_id'::bigint,:'d_lease_token'::uuid,:'d_lease_generation'::bigint,'worker-d',0) AS terminal_state \gset
DO $$ BEGIN
 IF :'terminal_state' <> 'dead_letter' THEN RAISE EXCEPTION 'max-attempt retry did not dead-letter task'; END IF;
 IF (SELECT state FROM pixel_identity_test.task_outbox WHERE outbox_id=:'b_outbox_id'::bigint) <> 'dead_letter' THEN
  RAISE EXCEPTION 'dead-letter state was not persisted';
 END IF;
END $$;
DO $$ DECLARE no_task boolean:=false; BEGIN
 IF EXISTS (SELECT 1 FROM pixel_identity_test.task_outbox WHERE state='pending' AND available_at<=now()) THEN
  RAISE EXCEPTION 'unexpected pending task remains after queue contract';
 END IF;
END $$;
RESET ROLE;

SELECT 'Pixel Work queue leasing, fencing, retry, dead-letter and crash-recovery contracts passed' AS result;
