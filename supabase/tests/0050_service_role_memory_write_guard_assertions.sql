-- Verify server writes authenticated by a Supabase sb_secret_* key.
-- PostgREST switches the active DB role to service_role; the legacy JWT role
-- claim is intentionally absent in this test. Runs in disposable CI only.
BEGIN;
DO $$
DECLARE
  test_user uuid := '10000000-0000-0000-0000-000000000092';
  saved_count integer;
BEGIN
  INSERT INTO auth.users(id) VALUES (test_user) ON CONFLICT (id) DO NOTHING;
  INSERT INTO public.assistant_memory_settings(user_id, assistant_id, enabled)
  VALUES (test_user, 'katarina', true)
  ON CONFLICT (user_id, assistant_id) DO UPDATE SET enabled = true;
END;
$$;

SET LOCAL ROLE service_role;
SELECT set_config('request.jwt.claim.role', '', true);
INSERT INTO public.assistant_memories(user_id, assistant_id, category, content)
VALUES ('10000000-0000-0000-0000-000000000092', 'katarina', 'project',
        'Katarina secret-key service role write');
RESET ROLE;

DO $$
DECLARE
  saved_count integer;
  saved_chars integer;
BEGIN
  SELECT count(*) INTO saved_count
    FROM public.assistant_memories
   WHERE user_id = '10000000-0000-0000-0000-000000000092'
     AND assistant_id = 'katarina';
  SELECT total_chars INTO saved_chars
    FROM private.assistant_memory_quotas
   WHERE user_id = '10000000-0000-0000-0000-000000000092'
     AND assistant_id = 'katarina';
  IF saved_count <> 1 OR saved_chars <> char_length('Katarina secret-key service role write') THEN
    RAISE EXCEPTION 'sb_secret_* service_role note insert or quota accounting failed';
  END IF;
END;
$$;
ROLLBACK;
