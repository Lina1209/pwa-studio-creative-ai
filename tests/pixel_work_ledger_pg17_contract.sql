-- Synthetic PG17 ledger tests; run after Pixel identity + quota contracts.
\set ON_ERROR_STOP on
-- Clear prior synthetic task activity and widen test-only quotas for this ledger phase.
UPDATE pixel_identity_test.tasks SET status='completed';
UPDATE pixel_identity_test.quota_policy SET user_daily_task_cap=10, user_rolling_24h_task_cap=10,
  global_daily_spend_cap_micros=2000, global_monthly_spend_cap_micros=5000, global_concurrency_cap=2;
-- Inject an outbox insert failure: task, reservation, and budget mutation must all roll back.
CREATE OR REPLACE FUNCTION pixel_identity_test.fail_outbox_insert()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.event_type='pixel.task.requested' THEN RAISE EXCEPTION 'synthetic outbox insert failure'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER pixel_outbox_failure_injection
BEFORE INSERT ON pixel_identity_test.task_outbox
FOR EACH ROW EXECUTE FUNCTION pixel_identity_test.fail_outbox_insert();
SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.admit_task_with_ledger(
   '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account',
   'research','ledger-admission-fail','ledger-fp-admission-fail');
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'injected outbox insert failure did not abort admission'; END IF;
END $$;
RESET ROLE;
DROP TRIGGER pixel_outbox_failure_injection ON pixel_identity_test.task_outbox;
DROP FUNCTION pixel_identity_test.fail_outbox_insert();
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-admission-fail')
 OR EXISTS (SELECT 1 FROM pixel_identity_test.reservations r JOIN pixel_identity_test.tasks t USING(task_id) WHERE t.idempotency_key='ledger-admission-fail')
 OR EXISTS (SELECT 1 FROM pixel_identity_test.budget_ledger l JOIN pixel_identity_test.tasks t USING(task_id) WHERE t.idempotency_key='ledger-admission-fail')
 OR EXISTS (SELECT 1 FROM pixel_identity_test.task_outbox o JOIN pixel_identity_test.tasks t USING(task_id) WHERE t.idempotency_key='ledger-admission-fail') THEN
   RAISE EXCEPTION 'partial task/hold state survived failed atomic admission';
 END IF;
 IF (SELECT available_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 200
 OR (SELECT reserved_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 300 THEN
   RAISE EXCEPTION 'budget changed despite failed atomic admission';
 END IF;
END $$;

SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);
-- Successful admission creates task, reservation, and hold ledger in one transaction.
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','ledger-settle-1','ledger-fp-1') AS settle_task_id \gset
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','ledger-settle-1','ledger-fp-1');
DO $$ BEGIN
 IF (SELECT count(*) FROM pixel_identity_test.task_outbox
   WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-settle-1')
     AND event_type='pixel.task.requested' AND state='pending') <> 1 THEN
   RAISE EXCEPTION 'atomic admission did not persist exactly one pending outbox event';
 END IF;
 IF (SELECT count(*) FROM pixel_identity_test.budget_ledger
   WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-settle-1')
     AND entry_type='hold') <> 1 THEN
   RAISE EXCEPTION 'atomic admission did not persist exactly one hold entry';
 END IF;
END $$;
-- Provider reports actual cost 60: unused 40 returns to available; 60 becomes spend.
SELECT pixel_identity_test.settle_task(:'settle_task_id','synthetic-provider','usage-ref-1',60);
SELECT pixel_identity_test.settle_task(:'settle_task_id','synthetic-provider','usage-ref-1',60);
RESET ROLE;
DO $$ BEGIN
 IF (SELECT state FROM pixel_identity_test.reservations WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-settle-1')) <> 'settled' THEN RAISE EXCEPTION 'settlement state missing'; END IF;
 IF (SELECT actual_cost_micros FROM pixel_identity_test.provider_usage WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-settle-1')) <> 60 THEN RAISE EXCEPTION 'actual provider cost not recorded'; END IF;
 IF (SELECT count(*) FROM pixel_identity_test.budget_ledger WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-settle-1') AND entry_type='settlement') <> 1 THEN RAISE EXCEPTION 'duplicate settlement ledger entry'; END IF;
 IF (SELECT spent_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 60 THEN RAISE EXCEPTION 'actual spend mismatch'; END IF;
 IF (SELECT available_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 140 THEN RAISE EXCEPTION 'unused reservation was not released'; END IF;
 IF (SELECT reserved_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 300 THEN RAISE EXCEPTION 'reserved balance mismatch after settlement'; END IF;
END $$;
-- A second, conflicting provider settlement must be rejected and must not alter spend.
SET ROLE service_role;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.settle_task(
   (SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-settle-1'),
   'different-provider','usage-ref-conflict',70);
 EXCEPTION WHEN unique_violation THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'conflicting duplicate settlement was accepted'; END IF;
END $$;
RESET ROLE;
DO $$ BEGIN
 IF (SELECT spent_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 60 THEN RAISE EXCEPTION 'conflicting settlement changed actual spend'; END IF;
END $$;
-- A confirmed pre-execution failure releases the entire hold; retries are idempotent.
SET ROLE service_role;
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','ledger-release-1','ledger-fp-release') AS release_task_id \gset
SELECT pixel_identity_test.release_task(:'release_task_id','provider_failed_before_execution');
SELECT pixel_identity_test.release_task(:'release_task_id','provider_failed_before_execution');
RESET ROLE;
DO $$ BEGIN
 IF (SELECT state FROM pixel_identity_test.reservations WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-release-1')) <> 'released' THEN RAISE EXCEPTION 'failed task hold not released'; END IF;
 IF (SELECT count(*) FROM pixel_identity_test.budget_ledger WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-release-1') AND entry_type='release') <> 1 THEN RAISE EXCEPTION 'duplicate release entry'; END IF;
 IF (SELECT available_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 140 THEN RAISE EXCEPTION 'failed task did not restore reservation'; END IF;
END $$;
-- Inject a settlement-ledger write failure. The entire settlement transaction must roll back.
SET ROLE service_role;
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','ledger-rollback-1','ledger-fp-rollback') AS rollback_task_id \gset
RESET ROLE;
CREATE OR REPLACE FUNCTION pixel_identity_test.fail_settlement_ledger_insert()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.entry_type='settlement' THEN RAISE EXCEPTION 'synthetic ledger write failure'; END IF;
 RETURN NEW;
END; $$;
CREATE TRIGGER pixel_ledger_failure_injection
BEFORE INSERT ON pixel_identity_test.budget_ledger
FOR EACH ROW EXECUTE FUNCTION pixel_identity_test.fail_settlement_ledger_insert();
SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.settle_task(
   (SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-rollback-1'),
   'synthetic-provider','usage-ref-rollback',50);
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'injected ledger failure did not abort settlement'; END IF;
END $$;
RESET ROLE;
DROP TRIGGER pixel_ledger_failure_injection ON pixel_identity_test.budget_ledger;
DROP FUNCTION pixel_identity_test.fail_settlement_ledger_insert();
DO $$ BEGIN
 IF EXISTS (SELECT 1 FROM pixel_identity_test.provider_usage
   WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-rollback-1')) THEN
   RAISE EXCEPTION 'provider usage escaped failed settlement transaction';
 END IF;
 IF (SELECT state FROM pixel_identity_test.reservations
   WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-rollback-1')) <> 'held' THEN
   RAISE EXCEPTION 'reservation state changed despite failed settlement';
 END IF;
 IF (SELECT reserved_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 400
 OR (SELECT spent_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 60 THEN
   RAISE EXCEPTION 'account balances changed despite failed settlement';
 END IF;
END $$;
SET ROLE service_role;
SELECT pixel_identity_test.release_task(
 (SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-rollback-1'),
 'rollback_test_cleanup');
RESET ROLE;
-- Unknown provider outcome remains reserved and cannot be refunded prematurely.
SET ROLE service_role;
SELECT pixel_identity_test.admit_task_with_ledger(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','ledger-unknown-1','ledger-fp-unknown') AS unknown_task_id \gset
SELECT pixel_identity_test.mark_reconciliation_required(:'unknown_task_id','pixel-unknown-event-1');
SELECT pixel_identity_test.mark_reconciliation_required(:'unknown_task_id','pixel-unknown-event-2');
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.release_task((SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-unknown-1'),'unknown_outcome');
 EXCEPTION WHEN check_violation THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'unknown outcome was released without reconciliation'; END IF;
END $$;
RESET ROLE;
DO $$ BEGIN
 IF (SELECT state FROM pixel_identity_test.reservations WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-unknown-1')) <> 'reconciliation_required' THEN RAISE EXCEPTION 'unknown outcome not retained for reconciliation'; END IF;
 IF (SELECT count(*) FROM pixel_identity_test.budget_ledger WHERE task_id=(SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-unknown-1') AND entry_type='unknown') <> 1 THEN RAISE EXCEPTION 'unknown event not idempotent'; END IF;
 IF (SELECT reserved_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account') <> 400 THEN RAISE EXCEPTION 'unknown outcome reservation was released'; END IF;
END $$;
-- A cost above the approved reserve is rejected without mutation.
SET ROLE service_role;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.settle_task((SELECT task_id FROM pixel_identity_test.tasks WHERE idempotency_key='ledger-unknown-1'),'synthetic-provider','usage-ref-over-cap',101);
 EXCEPTION WHEN numeric_value_out_of_range THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'provider overage exceeded reservation cap'; END IF;
END $$;
RESET ROLE;
SELECT 'Pixel Work reservation, settlement, release and unknown-outcome contracts passed' AS result;
