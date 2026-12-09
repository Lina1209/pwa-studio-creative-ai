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
