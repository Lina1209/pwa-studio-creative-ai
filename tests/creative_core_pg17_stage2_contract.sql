\set ON_ERROR_STOP on
-- Stage-2 owner/participant isolation and server-boundary assertions.
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',false);
DO $$
BEGIN
 IF (SELECT count(*) FROM public.assistant_conversations) <> 1 THEN RAISE EXCEPTION 'assistant conversation owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.assistant_messages) <> 1 THEN RAISE EXCEPTION 'assistant message owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.user_reports) <> 1 THEN RAISE EXCEPTION 'reporter self-read failed'; END IF;
 IF (SELECT count(*) FROM public.user_notifications) <> 1 THEN RAISE EXCEPTION 'notification owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.conversation_threads) <> 1 THEN RAISE EXCEPTION 'thread participant read failed'; END IF;
 IF (SELECT count(*) FROM public.direct_messages) <> 1 THEN RAISE EXCEPTION 'DM participant read failed'; END IF;
 IF (SELECT count(*) FROM public.user_blocks) <> 1 THEN RAISE EXCEPTION 'blocker self-read failed'; END IF;
 IF (SELECT count(*) FROM public.user_profiles) <> 1 THEN RAISE EXCEPTION 'public profile visibility failed'; END IF;
 IF has_table_privilege('authenticated','public.ai_usage','INSERT') THEN RAISE EXCEPTION 'authenticated can write ai_usage'; END IF;
 IF has_table_privilege('authenticated','public.admin_audit_log','INSERT') THEN RAISE EXCEPTION 'authenticated can write admin audit'; END IF;
 IF has_table_privilege('authenticated','public.user_suspensions','SELECT') THEN RAISE EXCEPTION 'authenticated can read suspensions'; END IF;
 IF has_table_privilege('authenticated','public.kati_realtime_voice_usage','INSERT') THEN RAISE EXCEPTION 'authenticated can write Kati voice usage'; END IF;
 IF has_table_privilege('authenticated','public.direct_messages','INSERT') THEN RAISE EXCEPTION 'authenticated can bypass DM server write path'; END IF;
 IF has_table_privilege('authenticated','public.conversation_threads','INSERT') THEN RAISE EXCEPTION 'authenticated can bypass thread server write path'; END IF;
END $$;
-- A private community profile is not visible to a different user.
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000003',false);
DO $$
BEGIN
 IF (SELECT count(*) FROM public.user_profiles) <> 1 THEN RAISE EXCEPTION 'private community profile leaked'; END IF;
 IF (SELECT count(*) FROM public.conversation_threads) <> 1 THEN RAISE EXCEPTION 'nonparticipant thread leak'; END IF;
 IF (SELECT count(*) FROM public.direct_messages) <> 1 THEN RAISE EXCEPTION 'nonparticipant message leak'; END IF;
 IF (SELECT count(*) FROM public.user_reports) <> 0 THEN RAISE EXCEPTION 'reporter privacy leak'; END IF;
 IF (SELECT count(*) FROM public.user_notifications) <> 0 THEN RAISE EXCEPTION 'notification privacy leak'; END IF;
 IF (SELECT count(*) FROM public.user_blocks) <> 0 THEN RAISE EXCEPTION 'block list privacy leak'; END IF;
END $$;
-- Reporter may submit only as themselves; invalid ownership must be rejected.
DO $$
BEGIN
 BEGIN
  INSERT INTO public.user_reports(reporter_user_id,category,description)
  VALUES ('00000000-0000-4000-8000-000000000001','spam','This should fail because caller is user C');
  RAISE EXCEPTION 'cross-user report insert unexpectedly succeeded';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET ROLE;
-- The service role bypasses RLS, but grants remain table-specific and narrow.
DO $$
BEGIN
 IF NOT has_table_privilege('service_role','public.ai_usage','INSERT') THEN RAISE EXCEPTION 'service role missing ai_usage insert'; END IF;
 IF has_table_privilege('service_role','public.ai_usage','SELECT') THEN RAISE EXCEPTION 'service role has unexpected ai_usage select'; END IF;
 IF NOT has_table_privilege('service_role','public.admin_audit_log','INSERT') THEN RAISE EXCEPTION 'service role missing audit insert'; END IF;
 IF NOT has_table_privilege('service_role','public.admin_audit_log','SELECT') THEN RAISE EXCEPTION 'service role missing audit select'; END IF;
 IF has_table_privilege('service_role','public.kati_realtime_voice_usage','INSERT') THEN RAISE EXCEPTION 'service role has unexpected Kati usage insert'; END IF;
END $$;
-- RLS is enabled on all 19 tables across stages 1 and 2.
DO $$
BEGIN
 IF (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
      WHERE n.nspname='public' AND c.relkind='r' AND c.relrowsecurity) <> 19 THEN
  RAISE EXCEPTION 'expected RLS on all 19 fixture tables';
 END IF;
END $$;
SELECT 'creative-core PostgreSQL 17 stage-2 checks passed' AS result;
