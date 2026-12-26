-- Assert Katarina receives a distinct opt-in memory namespace.
-- Runs only in the disposable full-migration CI database.
BEGIN;
DO $$
DECLARE
  test_user uuid := '10000000-0000-0000-0000-000000000091';
  katarina_count integer;
  kati_count integer;
  katarina_chars integer;
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
     WHERE conrelid='public.assistant_memories'::regclass
       AND conname='assistant_memories_assistant_id_check'
       AND pg_get_constraintdef(oid) LIKE '%katarina%'
  ) THEN
    RAISE EXCEPTION 'Katarina memory namespace is missing from assistant_memories constraint';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
     WHERE conrelid='public.assistant_memory_settings'::regclass
       AND conname='assistant_memory_settings_assistant_id_check'
       AND pg_get_constraintdef(oid) LIKE '%katarina%'
  ) THEN
    RAISE EXCEPTION 'Katarina memory namespace is missing from consent settings constraint';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
     WHERE conrelid='private.assistant_memory_quotas'::regclass
       AND conname='assistant_memory_quotas_assistant_id_check'
       AND pg_get_constraintdef(oid) LIKE '%katarina%'
  ) THEN
    RAISE EXCEPTION 'Katarina memory namespace is missing from quota constraint';
  END IF;

  INSERT INTO auth.users(id) VALUES (test_user) ON CONFLICT (id) DO NOTHING;
  PERFORM set_config('request.jwt.claim.role','service_role',true);

  INSERT INTO public.assistant_memory_settings(user_id,assistant_id,enabled)
  VALUES (test_user,'katarina',true);
  INSERT INTO public.assistant_memories(user_id,assistant_id,category,content)
  VALUES (test_user,'katarina','project','Katarina-only project context');

  SELECT count(*) INTO katarina_count FROM public.assistant_memories
   WHERE user_id=test_user AND assistant_id='katarina';
  SELECT count(*) INTO kati_count FROM public.assistant_memories
   WHERE user_id=test_user AND assistant_id='kati';
  SELECT total_chars INTO katarina_chars FROM private.assistant_memory_quotas
   WHERE user_id=test_user AND assistant_id='katarina';

  IF katarina_count <> 1 OR kati_count <> 0
     OR katarina_chars <> char_length('Katarina-only project context') THEN
    RAISE EXCEPTION 'Katarina memory was not isolated or quota accounting failed';
  END IF;

  UPDATE public.assistant_memory_settings SET enabled=false
   WHERE user_id=test_user AND assistant_id='katarina';
  IF NOT EXISTS (
    SELECT 1 FROM public.assistant_memories
     WHERE user_id=test_user AND assistant_id='katarina'
  ) THEN
    RAISE EXCEPTION 'Opt-out should stop use without silently deleting the user's notes';
  END IF;
END;
$$;
ROLLBACK;
