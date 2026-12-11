-- Minimal disposable PostgreSQL contract test for the Mem0 outbox migration.
DO $bootstrap$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN; END IF;
END
$bootstrap$;

CREATE SCHEMA IF NOT EXISTS private;
CREATE TABLE public.assistant_memory_settings (
  user_id uuid NOT NULL,
  assistant_id text NOT NULL,
  enabled boolean NOT NULL DEFAULT false,
  PRIMARY KEY(user_id, assistant_id)
);
CREATE TABLE public.assistant_memories (
  id uuid PRIMARY KEY,
  user_id uuid NOT NULL,
  assistant_id text NOT NULL,
  category text NOT NULL,
  content text NOT NULL
);

\i supabase/migrations/20261209000200_mem0_sync_outbox.sql

DO $assertions$
DECLARE
  u uuid := '12345678-1234-4234-8234-123456789abc';
  n uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  c integer;
BEGIN
  INSERT INTO public.assistant_memory_settings(user_id, assistant_id, enabled)
  VALUES (u, 'kati', true);

  INSERT INTO public.assistant_memories(id,user_id,assistant_id,category,content)
  VALUES (n,u,'kati','project','Kati project context');
  SELECT count(*) INTO c FROM private.mem0_sync_outbox
    WHERE user_id=u AND assistant_id='kati' AND event_type='upsert_note' AND source_note_id=n;
  IF c <> 1 THEN RAISE EXCEPTION 'note insert did not enqueue one upsert'; END IF;
  IF EXISTS (
    SELECT 1 FROM private.mem0_sync_outbox
     WHERE user_id=u AND assistant_id='kati' AND event_type='upsert_note'
       AND (payload ? 'content' OR payload ? 'category')
  ) THEN RAISE EXCEPTION 'outbox must not duplicate note content or category'; END IF;

  UPDATE public.assistant_memories SET content='Updated Kati context' WHERE id=n;
  SELECT count(*) INTO c FROM private.mem0_sync_outbox
    WHERE user_id=u AND assistant_id='kati' AND event_type='upsert_note' AND source_note_id=n;
  IF c <> 2 THEN RAISE EXCEPTION 'note update did not enqueue a second upsert'; END IF;

  DELETE FROM public.assistant_memories WHERE id=n;
  SELECT count(*) INTO c FROM private.mem0_sync_outbox
    WHERE user_id=u AND assistant_id='kati' AND event_type='delete_note' AND source_note_id=n;
  IF c <> 1 THEN RAISE EXCEPTION 'note delete did not enqueue targeted delete'; END IF;

  UPDATE public.assistant_memory_settings SET enabled=false
    WHERE user_id=u AND assistant_id='kati';
  SELECT count(*) INTO c FROM private.mem0_sync_outbox
    WHERE user_id=u AND assistant_id='kati' AND event_type='delete_namespace';
  IF c <> 1 THEN RAISE EXCEPTION 'consent off did not enqueue namespace deletion'; END IF;

  UPDATE public.assistant_memory_settings SET enabled=true
    WHERE user_id=u AND assistant_id='kati';
  SELECT count(*) INTO c FROM private.mem0_sync_outbox
    WHERE user_id=u AND assistant_id='kati' AND event_type='sync_namespace';
  IF c <> 2 THEN RAISE EXCEPTION 'consent on did not enqueue namespace rebuild (expected initial opt-in plus re-enable)'; END IF;

  IF EXISTS (
    SELECT 1 FROM private.mem0_sync_outbox
    WHERE assistant_id <> 'kati' AND user_id=u
  ) THEN RAISE EXCEPTION 'outbox event crossed assistant namespace'; END IF;
END
$assertions$;

-- Lease/ack/retry contract: stale workers cannot settle a reclaimed event.
DO $worker_assertions$
DECLARE
  claimed private.mem0_sync_outbox%rowtype;
  settled boolean;
  failed_status text;
BEGIN
  SELECT * INTO claimed
    FROM private.claim_mem0_sync_events(1, 30)
   LIMIT 1;
  IF claimed.id IS NULL OR claimed.status <> 'processing'
     OR claimed.attempts <> 1 OR claimed.claim_token IS NULL
     OR claimed.locked_until IS NULL THEN
    RAISE EXCEPTION 'worker claim did not establish a lease';
  END IF;

  SELECT private.complete_mem0_sync_event(claimed.id, gen_random_uuid()) INTO settled;
  IF settled IS NOT FALSE THEN
    RAISE EXCEPTION 'stale claim token unexpectedly completed event';
  END IF;

  SELECT private.complete_mem0_sync_event(claimed.id, claimed.claim_token) INTO settled;
  IF settled IS NOT TRUE THEN
    RAISE EXCEPTION 'valid claim token could not complete event';
  END IF;

  SELECT * INTO claimed
    FROM private.claim_mem0_sync_events(1, 30)
   LIMIT 1;
  IF claimed.id IS NULL THEN
    RAISE EXCEPTION 'worker could not claim second event';
  END IF;
  SELECT private.fail_mem0_sync_event(claimed.id, claimed.claim_token, 'temporary_provider_error')
    INTO failed_status;
  IF failed_status <> 'retry' THEN
    RAISE EXCEPTION 'first worker failure should schedule retry';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM private.mem0_sync_outbox
     WHERE id=claimed.id AND status='retry'
       AND available_at > now() AND claim_token IS NULL AND locked_until IS NULL
       AND last_error_code='temporary_provider_error'
  ) THEN
    RAISE EXCEPTION 'retry state/backoff was not persisted';
  END IF;

  IF has_function_privilege('authenticated',
       'private.claim_mem0_sync_events(integer,integer)', 'EXECUTE') THEN
    RAISE EXCEPTION 'authenticated role can claim private Mem0 events';
  END IF;
  IF NOT has_function_privilege('service_role',
       'private.claim_mem0_sync_events(integer,integer)', 'EXECUTE') THEN
    RAISE EXCEPTION 'service_role cannot claim Mem0 events';
  END IF;
END
$worker_assertions$;
