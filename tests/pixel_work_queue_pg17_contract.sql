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

CREATE TEMP TABLE queue_test_claims (
 worker text PRIMARY KEY, outbox_id bigint NOT NULL, task_id uuid NOT NULL,
 lease_token uuid NOT NULL, lease_generation bigint NOT NULL, attempts integer NOT NULL
);
GRANT SELECT,INSERT ON queue_test_claims TO service_role;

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
INSERT INTO queue_test_claims VALUES
 ('worker-a',:'a_outbox_id'::bigint,:'a_task_id'::uuid,:'a_lease_token'::uuid,:'a_lease_generation'::bigint,:'a_attempts'::integer),
 ('worker-b',:'b_outbox_id'::bigint,:'b_task_id'::uuid,:'b_lease_token'::uuid,:'b_lease_generation'::bigint,:'b_attempts'::integer);
DO $$ BEGIN
 IF (SELECT task_id FROM queue_test_claims WHERE worker='worker-a') =
    (SELECT task_id FROM queue_test_claims WHERE worker='worker-b') THEN RAISE EXCEPTION 'two workers claimed the same task'; END IF;
 IF EXISTS (SELECT 1 FROM queue_test_claims WHERE attempts<>1) THEN
  RAISE EXCEPTION 'first claim attempt counter incorrect';
 END IF;
END $$;
SELECT pixel_identity_test.heartbeat_task_lease(
 :'a_outbox_id'::bigint, :'a_lease_token'::uuid, :'a_lease_generation'::bigint,'worker-a',45);

-- Simulate worker A crashing: lease expires, worker C reclaims with a new fencing token.
UPDATE pixel_identity_test.task_outbox SET lease_until=now()-interval '1 second'
 WHERE outbox_id=:'a_outbox_id'::bigint;
SELECT * FROM pixel_identity_test.claim_next_task('worker-c',30) \gset c_
INSERT INTO queue_test_claims VALUES
 ('worker-c',:'c_outbox_id'::bigint,:'c_task_id'::uuid,:'c_lease_token'::uuid,:'c_lease_generation'::bigint,:'c_attempts'::integer);
DO $$ BEGIN
 IF (SELECT outbox_id FROM queue_test_claims WHERE worker='worker-c') <>
    (SELECT outbox_id FROM queue_test_claims WHERE worker='worker-a') THEN RAISE EXCEPTION 'expired lease was not reclaimed'; END IF;
 IF (SELECT attempts FROM queue_test_claims WHERE worker='worker-c') <> 2
    OR (SELECT lease_generation FROM queue_test_claims WHERE worker='worker-c') <>
       (SELECT lease_generation+1 FROM queue_test_claims WHERE worker='worker-a') THEN
  RAISE EXCEPTION 'reclaimed lease did not advance attempt and fencing generation';
 END IF;
 IF (SELECT lease_token FROM queue_test_claims WHERE worker='worker-c') =
    (SELECT lease_token FROM queue_test_claims WHERE worker='worker-a') THEN RAISE EXCEPTION 'reclaimed lease reused stale token'; END IF;
END $$;
DO $$ DECLARE rejected boolean:=false; v_id bigint; v_token uuid; v_generation bigint; BEGIN
 SELECT outbox_id,lease_token,lease_generation INTO v_id,v_token,v_generation
  FROM queue_test_claims WHERE worker='worker-a';
 BEGIN PERFORM pixel_identity_test.acknowledge_task(v_id,v_token,v_generation,'worker-a');
 EXCEPTION WHEN object_not_in_prerequisite_state THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'stale worker acknowledged a reclaimed lease'; END IF;
END $$;
SELECT pixel_identity_test.settle_task(:'c_task_id'::uuid,'synthetic-provider','queue-usage-1',60);
SELECT pixel_identity_test.acknowledge_task(
 :'c_outbox_id'::bigint,:'c_lease_token'::uuid,:'c_lease_generation'::bigint,'worker-c');

-- Retry is requeued; reaching max_attempts moves the event to dead_letter.
SELECT pixel_identity_test.retry_task(
 :'b_outbox_id'::bigint,:'b_lease_token'::uuid,:'b_lease_generation'::bigint,'worker-b',0);
UPDATE pixel_identity_test.task_outbox SET max_attempts=2
 WHERE outbox_id=:'b_outbox_id'::bigint;
SELECT * FROM pixel_identity_test.claim_next_task('worker-d',30) \gset d_
INSERT INTO queue_test_claims VALUES
 ('worker-d',:'d_outbox_id'::bigint,:'d_task_id'::uuid,:'d_lease_token'::uuid,:'d_lease_generation'::bigint,:'d_attempts'::integer);
DO $$ BEGIN
 IF (SELECT outbox_id FROM queue_test_claims WHERE worker='worker-d') <>
    (SELECT outbox_id FROM queue_test_claims WHERE worker='worker-b')
    OR (SELECT attempts FROM queue_test_claims WHERE worker='worker-d') <> 2 THEN
  RAISE EXCEPTION 'retry did not increment the attempt count';
 END IF;
END $$;
SELECT pixel_identity_test.retry_task(
 :'d_outbox_id'::bigint,:'d_lease_token'::uuid,:'d_lease_generation'::bigint,'worker-d',0);
DO $$ BEGIN
 IF (SELECT state FROM pixel_identity_test.task_outbox
     WHERE outbox_id=(SELECT outbox_id FROM queue_test_claims WHERE worker='worker-b')) <> 'dead_letter' THEN
  RAISE EXCEPTION 'max-attempt retry did not persist dead-letter state';
 END IF;
 IF EXISTS (SELECT 1 FROM pixel_identity_test.task_outbox WHERE state='pending' AND available_at<=now()) THEN
  RAISE EXCEPTION 'unexpected pending task remains after queue contract';
 END IF;
END $$;
-- Unknown provider outcome cannot be retried or acknowledged until reconciled.
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
 'research','queue-unknown-1','queue-fp-unknown') AS unknown_task_id \\gset
SELECT pixel_identity_test.mark_reconciliation_required(:'unknown_task_id'::uuid,'queue-unknown-event');
SELECT * FROM pixel_identity_test.claim_next_task('worker-e',30) \\gset e_
INSERT INTO queue_test_claims VALUES
 ('worker-e',:'e_outbox_id'::bigint,:'e_task_id'::uuid,:'e_lease_token'::uuid,:'e_lease_generation'::bigint,:'e_attempts'::integer);
DO $$ DECLARE rejected boolean:=false; v_id bigint; v_token uuid; v_generation bigint; BEGIN
 SELECT outbox_id,lease_token,lease_generation INTO v_id,v_token,v_generation
  FROM queue_test_claims WHERE worker='worker-e';
 BEGIN PERFORM pixel_identity_test.retry_task(v_id,v_token,v_generation,'worker-e',0);
 EXCEPTION WHEN check_violation THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'unknown provider outcome was retried before reconciliation'; END IF;
 IF (SELECT state FROM pixel_identity_test.task_outbox WHERE outbox_id=v_id) <> 'leased' THEN
  RAISE EXCEPTION 'rejected unknown-outcome retry changed queue state';
 END IF;
 IF (SELECT state FROM pixel_identity_test.reservations WHERE task_id=(SELECT task_id FROM queue_test_claims WHERE worker='worker-e')) <> 'reconciliation_required' THEN
  RAISE EXCEPTION 'unknown provider outcome did not retain reconciliation hold';
 END IF;
END $$;
DO $$ DECLARE rejected boolean:=false; v_id bigint; v_token uuid; v_generation bigint; BEGIN
 SELECT outbox_id,lease_token,lease_generation INTO v_id,v_token,v_generation
  FROM queue_test_claims WHERE worker='worker-e';
 BEGIN PERFORM pixel_identity_test.acknowledge_task(v_id,v_token,v_generation,'worker-e');
 EXCEPTION WHEN check_violation THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'unknown provider outcome was acknowledged before settlement'; END IF;
END $$;
RESET ROLE;

SELECT 'Pixel Work queue leasing, fencing, retry, dead-letter and crash-recovery contracts passed' AS result;
