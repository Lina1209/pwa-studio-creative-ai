-- Run after 0029_mem0_sync_outbox_assertions.sql in the same disposable PostgreSQL DB.
\i supabase/migrations/20261209000300_mem0_consent_fencing.sql

DO $consent_fencing$
DECLARE
  u uuid := '12345678-1234-4234-8234-123456789abc';
  n uuid := 'bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
  current_version bigint;
  old_delete_version bigint;
  old_delete_target_version bigint;
  old_upsert_version bigint;
BEGIN
  SELECT mem0_consent_version INTO current_version
    FROM public.assistant_memory_settings
   WHERE user_id=u AND assistant_id='kati';
  IF current_version <> 0 THEN
    RAISE EXCEPTION 'unexpected initial consent version: %', current_version;
  END IF;

  INSERT INTO public.assistant_memories(id,user_id,assistant_id,category,content)
  VALUES (n,u,'kati','project','Versioned Kati context');
  SELECT (payload->>'consent_version')::bigint INTO old_upsert_version
    FROM private.mem0_sync_outbox
   WHERE user_id=u AND assistant_id='kati' AND event_type='upsert_note' AND source_note_id=n
   ORDER BY id DESC LIMIT 1;
  IF old_upsert_version <> 0 THEN
    RAISE EXCEPTION 'upsert event missing consent generation';
  END IF;
  IF EXISTS (
    SELECT 1 FROM private.mem0_sync_outbox
     WHERE user_id=u AND assistant_id='kati' AND event_type='upsert_note'
       AND source_note_id=n AND (payload ? 'content' OR payload ? 'category')
  ) THEN RAISE EXCEPTION 'fenced outbox must not duplicate note content or category'; END IF;

  UPDATE public.assistant_memory_settings SET enabled=false
   WHERE user_id=u AND assistant_id='kati';
  SELECT mem0_consent_version INTO current_version
    FROM public.assistant_memory_settings WHERE user_id=u AND assistant_id='kati';
  IF current_version <> 1 THEN RAISE EXCEPTION 'opt-out did not advance consent generation'; END IF;
  SELECT (payload->>'consent_version')::bigint,
         (payload->>'target_consent_version')::bigint
    INTO old_delete_version, old_delete_target_version
    FROM private.mem0_sync_outbox
   WHERE user_id=u AND assistant_id='kati' AND event_type='delete_namespace'
   ORDER BY id DESC LIMIT 1;
  IF old_delete_version <> 1 THEN RAISE EXCEPTION 'namespace delete lacks opt-out generation'; END IF;
  IF old_delete_target_version <> 0 THEN
    RAISE EXCEPTION 'namespace delete must target the previous remote generation';
  END IF;

  UPDATE public.assistant_memory_settings SET enabled=true
   WHERE user_id=u AND assistant_id='kati';
  SELECT mem0_consent_version INTO current_version
    FROM public.assistant_memory_settings WHERE user_id=u AND assistant_id='kati';
  IF current_version <> 2 THEN RAISE EXCEPTION 're-consent did not advance generation'; END IF;

  IF old_delete_version = current_version OR old_upsert_version = current_version THEN
    RAISE EXCEPTION 'stale events were not fenced from the current consent generation';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM private.mem0_sync_outbox
     WHERE user_id=u AND assistant_id='kati' AND event_type='sync_namespace'
       AND (payload->>'consent_version')::bigint = current_version
  ) THEN
    RAISE EXCEPTION 're-consent did not enqueue a current-generation rebuild';
  END IF;
END
$consent_fencing$;
