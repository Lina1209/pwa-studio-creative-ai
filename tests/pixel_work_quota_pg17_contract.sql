-- Synthetic PG17 quota checks. Run after identity fixture and quota fixture.
\set ON_ERROR_STOP on
INSERT INTO pixel_identity_test.quota_policy VALUES(true,250,2,3,350,700,10);
INSERT INTO pixel_identity_test.task_pricing VALUES('research',100,true),('repository_audit',150,true);
SET ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',false);
-- Existing identity contract task counts toward the first requester’s daily/rolling limits.
SELECT pixel_identity_test.admit_task_with_quotas(
 '00000000-0000-4000-8000-000000000001','studio-pixel-operating-account','research','quota-a-2','quota-fp-a-2');
RESET ROLE;
DO $$ BEGIN
 IF (SELECT count(*) FROM pixel_identity_test.tasks WHERE requested_by_user_id='00000000-0000-4000-8000-000000000001' AND created_at>=date_trunc('day',now())) <> 2 THEN RAISE EXCEPTION 'expected two daily tasks'; END IF;
END $$;
-- Third task for requester A exceeds daily cap; transaction must not mutate the account.
SET ROLE service_role;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.admit_task_with_quotas('00000000-0000-4000-8000-000000000001','studio-pixel-operating-account','research','quota-a-3','quota-fp-a-3');
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'daily user cap was not enforced'; END IF;
END $$;
RESET ROLE;
-- User B can submit, but the global daily reservation cap is then exhausted.
SET ROLE service_role;
SELECT pixel_identity_test.admit_task_with_quotas(
 '00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','quota-b-1','quota-fp-b-1');
RESET ROLE;
DO $$ BEGIN
 IF (SELECT sum(reserved_micros) FROM pixel_identity_test.tasks) <> 300 THEN RAISE EXCEPTION 'unexpected reserved total before global-cap test'; END IF;
END $$;
SET ROLE service_role;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.admit_task_with_quotas('00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','quota-b-2','quota-fp-b-2');
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'global daily spend cap was not enforced'; END IF;
END $$;
RESET ROLE;
DO $$ BEGIN
 IF (SELECT count(*) FROM pixel_identity_test.tasks) <> 3 THEN RAISE EXCEPTION 'rejected tasks leaked into task table'; END IF;
 IF (SELECT available_micros FROM pixel_identity_test.studio_budget_accounts WHERE budget_account_id='studio-pixel-operating-account' ) <> 200 THEN RAISE EXCEPTION 'rejected quota admission changed budget balance'; END IF;
END $$;
-- Rolling 24-hour quota is checked separately from the calendar-day cap.
SET ROLE service_role;
UPDATE pixel_identity_test.quota_policy SET user_rolling_24h_task_cap=1;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.admit_task_with_quotas('00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','quota-b-rolling','quota-fp-b-rolling');
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'rolling 24-hour user quota was not enforced'; END IF;
END $$;
UPDATE pixel_identity_test.quota_policy SET user_rolling_24h_task_cap=3;
-- Server-owned task pricing cannot exceed the configured per-task hard cap.
UPDATE pixel_identity_test.task_pricing SET reserve_micros=300 WHERE task_kind='research';
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.admit_task_with_quotas('00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','quota-b-task-cap','quota-fp-b-task-cap');
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'per-task hard cap was not enforced'; END IF;
END $$;
UPDATE pixel_identity_test.task_pricing SET reserve_micros=100 WHERE task_kind='research';
RESET ROLE;
-- Monthly cap is independently enforced when the daily cap is relaxed.
SET ROLE service_role;
UPDATE pixel_identity_test.quota_policy SET global_daily_spend_cap_micros=1000, global_monthly_spend_cap_micros=350;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.admit_task_with_quotas('00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','quota-b-monthly','quota-fp-b-monthly');
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'global monthly spend cap was not enforced'; END IF;
END $$;
-- Concurrency cap is independently enforced against active tasks.
UPDATE pixel_identity_test.quota_policy SET global_monthly_spend_cap_micros=1000, global_concurrency_cap=2;
DO $$ DECLARE rejected boolean:=false; BEGIN
 BEGIN PERFORM pixel_identity_test.admit_task_with_quotas('00000000-0000-4000-8000-000000000002','studio-pixel-operating-account','research','quota-b-concurrency','quota-fp-b-concurrency');
 EXCEPTION WHEN raise_exception THEN rejected:=true; END;
 IF NOT rejected THEN RAISE EXCEPTION 'global concurrency cap was not enforced'; END IF;
END $$;
RESET ROLE;
SELECT 'Pixel Work atomic quota contract checks passed' AS result;
