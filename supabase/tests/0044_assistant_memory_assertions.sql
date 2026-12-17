-- Assertions for explicit-consent assistant memory foundation.
-- Runs only in the disposable full-migration CI database.
DO $$
DECLARE
  test_user uuid := '10000000-0000-0000-0000-000000000091';
  test_note uuid;
  quota_count integer;
  quota_chars integer;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
     WHERE n.nspname='public' AND c.relname='assistant_memories' AND c.relrowsecurity
  ) THEN RAISE EXCEPTION 'assistant_memories must have RLS enabled'; END IF;

  IF has_table_privilege('anon','public.assistant_memories','INSERT')
     OR has_table_privilege('authenticated','public.assistant_memories','INSERT') THEN
    RAISE EXCEPTION 'browser roles must not write assistant memories directly';
  END IF;
  IF NOT has_table_privilege('service_role','public.assistant_memories','INSERT') THEN
    RAISE EXCEPTION 'backend service role must be able to write after verified auth';
  END IF;

  INSERT INTO auth.users(id) VALUES (test_user) ON CONFLICT (id) DO NOTHING;
  PERFORM set_config('request.jwt.claim.role','service_role',true);

  INSERT INTO public.assistant_memory_settings(user_id,assistant_id,enabled)
  VALUES (test_user,'pixel',false)
  ON CONFLICT (user_id,assistant_id) DO UPDATE SET enabled=false;

  BEGIN
    INSERT INTO public.assistant_memories(user_id,assistant_id,category,content)
    VALUES (test_user,'pixel','workflow','Must not be stored without consent');
    RAISE EXCEPTION 'note insert unexpectedly succeeded without consent';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;

  UPDATE public.assistant_memory_settings SET enabled=true
   WHERE user_id=test_user AND assistant_id='pixel';

  INSERT INTO public.assistant_memories(user_id,assistant_id,category,content)
  VALUES (test_user,'pixel','workflow','Use isolated draft branches')
  RETURNING id INTO test_note;

  SELECT note_count,total_chars INTO quota_count,quota_chars
    FROM private.assistant_memory_quotas
   WHERE user_id=test_user AND assistant_id='pixel';
  IF quota_count <> 1 OR quota_chars <> char_length('Use isolated draft branches') THEN
    RAISE EXCEPTION 'private quota ledger did not track inserted note';
  END IF;

  UPDATE public.assistant_memory_settings SET enabled=false
   WHERE user_id=test_user AND assistant_id='pixel';

  -- Existing notes remain manageable after opt-out, but new notes are blocked.
  UPDATE public.assistant_memories SET content='Updated while memory is off'
   WHERE id=test_note AND user_id=test_user AND assistant_id='pixel';
  IF NOT FOUND THEN RAISE EXCEPTION 'editing existing note after opt-out should remain possible'; END IF;

  BEGIN
    INSERT INTO public.assistant_memories(user_id,assistant_id,category,content)
    VALUES (test_user,'pixel','workflow','Second note while disabled');
    RAISE EXCEPTION 'note insert unexpectedly succeeded after opt-out';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;

  DELETE FROM public.assistant_memories
   WHERE id=test_note AND user_id=test_user AND assistant_id='pixel';
  IF EXISTS (SELECT 1 FROM private.assistant_memory_quotas
              WHERE user_id=test_user AND assistant_id='pixel') THEN
    RAISE EXCEPTION 'quota row should be removed after deleting the last note';
  END IF;
END;
$$;

-- The finance auditor space is never directly readable with a browser JWT;
-- the owner-only API performs the fresh MFA check before using service_role.
BEGIN;
SET LOCAL ROLE service_role;
SELECT set_config('request.jwt.claim.role','service_role',true);
INSERT INTO public.assistant_memory_settings(user_id,assistant_id,enabled)
VALUES ('10000000-0000-0000-0000-000000000091','finance_auditor',true)
ON CONFLICT (user_id,assistant_id) DO UPDATE SET enabled=true;
INSERT INTO public.assistant_memories(user_id,assistant_id,category,content)
VALUES ('10000000-0000-0000-0000-000000000091','finance_auditor','workflow','Owner-only note');
RESET ROLE;
SET LOCAL ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','10000000-0000-0000-0000-000000000091',true);
SELECT set_config('request.jwt.claim.role','authenticated',true);
DO $$
DECLARE
  visible_notes integer;
  visible_settings integer;
BEGIN
  SELECT count(*) INTO visible_notes FROM public.assistant_memories
   WHERE user_id='10000000-0000-0000-0000-000000000091'
     AND assistant_id='finance_auditor';
  SELECT count(*) INTO visible_settings FROM public.assistant_memory_settings
   WHERE user_id='10000000-0000-0000-0000-000000000091'
     AND assistant_id='finance_auditor';
  IF visible_notes <> 0 OR visible_settings <> 0 THEN
    RAISE EXCEPTION 'browser JWT must not read finance auditor memory or consent settings';
  END IF;
END;
$$;
ROLLBACK;
