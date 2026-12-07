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


DO $$
DECLARE
  first_reservation record;
  duplicate_reservation record;
  claimed_operation record;
  conflict_seen boolean := false;
BEGIN
  SELECT * INTO first_reservation
  FROM public.reserve_media_upload(
    '10000000-0000-0000-0000-000000000001',
    'ci-idempotency-key-001',
    repeat('a', 64),
    '10000000-0000-0000-0000-000000000001/uploads/ci-first.png',
    'ci-first.png',
    'image/png',
    null,
    123,
    'image'
  );

  SELECT * INTO duplicate_reservation
  FROM public.reserve_media_upload(
    '10000000-0000-0000-0000-000000000001',
    'ci-idempotency-key-001',
    repeat('a', 64),
    '10000000-0000-0000-0000-000000000001/uploads/ci-duplicate.png',
    'ci-first.png',
    'image/png',
    null,
    123,
    'image'
  );

  IF NOT first_reservation.created
     OR duplicate_reservation.created
     OR duplicate_reservation.object_path <> first_reservation.object_path
     OR duplicate_reservation.state <> 'uploading' THEN
    RAISE EXCEPTION 'idempotent reservation did not return the original in-flight operation';
  END IF;

  BEGIN
    PERFORM * FROM public.reserve_media_upload(
      '10000000-0000-0000-0000-000000000001',
      'ci-idempotency-key-001',
      repeat('b', 64),
      '10000000-0000-0000-0000-000000000001/uploads/ci-conflict.png',
      'different.png',
      'image/png',
      null,
      123,
      'image'
    );
  EXCEPTION WHEN SQLSTATE '22023' THEN
    conflict_seen := true;
  END;

  IF NOT conflict_seen THEN
    RAISE EXCEPTION 'reusing an idempotency key with a different fingerprint was not rejected';
  END IF;

  UPDATE public.media_upload_operations
  SET updated_at = now() - interval '20 minutes'
  WHERE owner_id = '10000000-0000-0000-0000-000000000001'
    AND idempotency_key = 'ci-idempotency-key-001';

  SELECT * INTO claimed_operation
  FROM public.claim_stale_media_uploads(now() - interval '10 minutes', 300, 10);

  IF claimed_operation.lease_token IS NULL
     OR claimed_operation.object_path <> first_reservation.object_path THEN
    RAISE EXCEPTION 'stale media upload was not claimed with a lease';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM public.claim_stale_media_uploads(now(), 300, 10)
  ) THEN
    RAISE EXCEPTION 'an active recovery lease was claimed twice';
  END IF;
END $$;

\echo 'PASS: idempotent reservations, fingerprint conflicts and recovery leases verified.'
