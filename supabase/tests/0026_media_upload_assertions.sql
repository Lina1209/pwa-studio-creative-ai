-- Assertions for migration 0026; executed only in disposable PostgreSQL CI.
\set ON_ERROR_STOP on

DO $$
BEGIN
  IF to_regclass('public.media_upload_operations') IS NULL THEN
    RAISE EXCEPTION 'media_upload_operations table is missing';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_indexes
    WHERE schemaname = 'public' AND indexname = 'media_upload_operations_recovery_idx'
  ) THEN
    RAISE EXCEPTION 'media upload recovery index is missing';
  END IF;
  IF has_table_privilege('authenticated', 'public.media_upload_operations', 'SELECT')
     OR has_table_privilege('authenticated', 'public.media_upload_operations', 'INSERT')
     OR has_table_privilege('authenticated', 'public.media_upload_operations', 'UPDATE') THEN
    RAISE EXCEPTION 'authenticated role must not access upload operation ledger';
  END IF;
  IF NOT has_function_privilege('service_role',
       'public.reserve_media_upload(uuid,text,text,text,text,text,uuid,bigint,text)', 'EXECUTE')
     OR has_function_privilege('authenticated',
       'public.reserve_media_upload(uuid,text,text,text,text,text,uuid,bigint,text)', 'EXECUTE') THEN
    RAISE EXCEPTION 'media upload reservation RPC grants are incorrect';
  END IF;
  IF NOT has_function_privilege('service_role',
       'public.claim_stale_media_uploads(timestamp with time zone,integer,integer)', 'EXECUTE')
     OR has_function_privilege('authenticated',
       'public.claim_stale_media_uploads(timestamp with time zone,integer,integer)', 'EXECUTE') THEN
    RAISE EXCEPTION 'media upload recovery RPC grants are incorrect';
  END IF;
END $$;

\echo 'PASS: media upload ledger is private and recovery RPCs are server-only.'
