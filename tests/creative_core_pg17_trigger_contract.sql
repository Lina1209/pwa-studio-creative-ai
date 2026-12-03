\set ON_ERROR_STOP on
-- Verify trigger side effects and server-only Kati voice quota function.
UPDATE public.assistant_conversations SET updated_at='2000-01-01T00:00:00Z' WHERE id='20000000-0000-4000-8000-000000000001';
INSERT INTO public.assistant_messages(conversation_id,user_id,role,content) VALUES
('20000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001','user','trigger timestamp test');
DO $$ BEGIN
 IF (SELECT updated_at FROM public.assistant_conversations WHERE id='20000000-0000-4000-8000-000000000001') <= '2000-01-01T00:00:00Z' THEN RAISE EXCEPTION 'assistant conversation timestamp trigger failed'; END IF;
END $$;
SET ROLE service_role;
DO $$ BEGIN
 BEGIN
  INSERT INTO public.user_profiles(user_id,username,display_name) VALUES('00000000-0000-4000-8000-000000000003','fixture_c',' fixture a ');
  RAISE EXCEPTION 'case-insensitive duplicate display name unexpectedly accepted';
 EXCEPTION WHEN unique_violation THEN NULL;
 END;
 IF has_function_privilege('authenticated','public.consume_kati_realtime_session(uuid,integer,integer)','EXECUTE') THEN RAISE EXCEPTION 'authenticated can execute Kati quota function'; END IF;
 IF has_function_privilege('anon','public.consume_kati_realtime_session(uuid,integer,integer)','EXECUTE') THEN RAISE EXCEPTION 'anon can execute Kati quota function'; END IF;
END $$;
RESET ROLE;
UPDATE public.kati_realtime_voice_usage SET hour_bucket=now(),hourly_sessions=0,day_bucket=current_date,daily_sessions=0 WHERE user_id='00000000-0000-4000-8000-000000000001';
SET ROLE service_role;
DO $$ DECLARE a boolean; b boolean; c boolean; BEGIN
 a:=public.consume_kati_realtime_session('00000000-0000-4000-8000-000000000001',2,3);
 b:=public.consume_kati_realtime_session('00000000-0000-4000-8000-000000000001',2,3);
 c:=public.consume_kati_realtime_session('00000000-0000-4000-8000-000000000001',2,3);
 IF NOT a OR NOT b OR c THEN RAISE EXCEPTION 'Kati hourly quota enforcement failed'; END IF;
END $$;
RESET ROLE;
DO $$ BEGIN
 IF (SELECT hourly_sessions FROM public.kati_realtime_voice_usage WHERE user_id='00000000-0000-4000-8000-000000000001')<>2 THEN RAISE EXCEPTION 'Kati hourly usage counter incorrect'; END IF;
END $$;
SELECT 'creative-core trigger and Kati quota checks passed' AS result;
