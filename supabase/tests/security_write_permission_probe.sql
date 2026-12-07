-- Disposable security regression probe. Must run only against the CI database.
\set ON_ERROR_STOP on

\echo '=== Authenticated privilege catalog (false means server-owned) ==='
SELECT
  has_table_privilege('authenticated', 'public.generation_jobs', 'INSERT') AS generation_jobs_insert,
  has_table_privilege('authenticated', 'public.generation_jobs', 'UPDATE') AS generation_jobs_update,
  has_table_privilege('authenticated', 'public.generation_jobs', 'DELETE') AS generation_jobs_delete,
  has_table_privilege('authenticated', 'public.media_assets', 'INSERT') AS media_assets_insert,
  has_table_privilege('authenticated', 'public.media_assets', 'UPDATE') AS media_assets_update,
  has_table_privilege('authenticated', 'public.media_assets', 'DELETE') AS media_assets_delete,
  has_column_privilege('authenticated', 'public.user_reports', 'status', 'INSERT') AS report_status_insert,
  has_column_privilege('authenticated', 'public.user_reports', 'moderator_note', 'INSERT') AS report_note_insert,
  has_column_privilege('authenticated', 'public.user_reports', 'reviewed_by', 'INSERT') AS report_reviewer_insert,
  has_column_privilege('authenticated', 'public.user_reports', 'reviewed_at', 'INSERT') AS report_reviewed_at_insert;

DO $$
BEGIN
  IF has_table_privilege('authenticated', 'public.generation_jobs', 'INSERT')
     OR has_table_privilege('authenticated', 'public.generation_jobs', 'UPDATE')
     OR has_table_privilege('authenticated', 'public.generation_jobs', 'DELETE')
     OR has_table_privilege('authenticated', 'public.media_assets', 'INSERT')
     OR has_table_privilege('authenticated', 'public.media_assets', 'UPDATE')
     OR has_table_privilege('authenticated', 'public.media_assets', 'DELETE')
     OR has_column_privilege('authenticated', 'public.user_reports', 'status', 'INSERT')
     OR has_column_privilege('authenticated', 'public.user_reports', 'moderator_note', 'INSERT')
     OR has_column_privilege('authenticated', 'public.user_reports', 'reviewed_by', 'INSERT')
     OR has_column_privilege('authenticated', 'public.user_reports', 'reviewed_at', 'INSERT')
  THEN
    RAISE EXCEPTION 'Authenticated role still has a server-owned write privilege';
  END IF;
END $$;

\echo '=== Storage policies mentioning exports ==='
SELECT policyname, cmd, qual, with_check
FROM pg_policies
WHERE schemaname = 'storage' AND tablename = 'objects'
  AND (coalesce(qual, '') ILIKE '%studio-exports%'
       OR coalesce(with_check, '') ILIKE '%studio-exports%')
ORDER BY policyname;

\echo '=== Authenticated DML enforcement ==='
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub', '10000000-0000-0000-0000-000000000001', false);

DO $$
BEGIN
  BEGIN
    INSERT INTO public.generation_jobs (owner_id, kind, prompt)
    VALUES (auth.uid(), 'image', 'must be rejected');
    RAISE EXCEPTION 'generation_jobs INSERT unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: generation_jobs INSERT denied';
  END;
  BEGIN
    UPDATE public.generation_jobs SET status = 'succeeded';
    RAISE EXCEPTION 'generation_jobs UPDATE unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: generation_jobs UPDATE denied';
  END;
  BEGIN
    INSERT INTO public.media_assets (
      owner_id, kind, bucket_id, object_path, mime_type, file_size_bytes,
      file_name, file_type, storage_path
    ) VALUES (
      auth.uid(), 'image', 'studio-media', auth.uid()::text || '/probe.png',
      'image/png', 12, 'probe.png', 'image/png', auth.uid()::text || '/probe.png'
    );
    RAISE EXCEPTION 'media_assets INSERT unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: media_assets INSERT denied';
  END;
  BEGIN
    UPDATE public.media_assets SET metadata = '{"probe":true}'::jsonb;
    RAISE EXCEPTION 'media_assets UPDATE unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: media_assets UPDATE denied';
  END;
  BEGIN
    DELETE FROM public.media_assets;
    RAISE EXCEPTION 'media_assets DELETE unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: media_assets DELETE denied';
  END;
  BEGIN
    INSERT INTO public.user_reports (
      reporter_user_id, reported_user_id, category, description,
      status, moderator_note, reviewed_by, reviewed_at
    ) VALUES (
      auth.uid(), auth.uid(), 'other', 'Must reject client moderation fields',
      'resolved', 'client-controlled', auth.uid(), now()
    );
    RAISE EXCEPTION 'user_reports moderation fields unexpectedly writable';
  EXCEPTION WHEN insufficient_privilege THEN
    RAISE NOTICE 'PASS: user_reports moderation fields denied';
  END;
END $$;

-- Ordinary report submission remains available with only user-owned fields.
INSERT INTO public.user_reports (
  reporter_user_id, reported_user_id, category, description
) VALUES (
  auth.uid(), auth.uid(), 'other', 'Allowed ordinary user report submission'
);

RESET ROLE;
\echo 'PASS: server-owned writes denied; ordinary report submission allowed.'


\echo '=== Backend service_role write permissions ==='
DO $$
BEGIN
  IF NOT has_table_privilege('service_role', 'public.generation_jobs', 'SELECT')
     OR NOT has_table_privilege('service_role', 'public.generation_jobs', 'INSERT')
     OR NOT has_table_privilege('service_role', 'public.generation_jobs', 'UPDATE')
     OR NOT has_table_privilege('service_role', 'public.generation_jobs', 'DELETE')
     OR NOT has_table_privilege('service_role', 'public.media_assets', 'SELECT')
     OR NOT has_table_privilege('service_role', 'public.media_assets', 'INSERT')
     OR NOT has_table_privilege('service_role', 'public.media_assets', 'UPDATE')
     OR NOT has_table_privilege('service_role', 'public.media_assets', 'DELETE')
     OR NOT has_table_privilege('service_role', 'public.user_reports', 'SELECT')
     OR NOT has_table_privilege('service_role', 'public.user_reports', 'INSERT')
     OR NOT has_table_privilege('service_role', 'public.user_reports', 'UPDATE')
     OR NOT has_table_privilege('service_role', 'public.user_reports', 'DELETE')
  THEN
    RAISE EXCEPTION 'Backend service_role is missing required server-owned write privileges';
  END IF;
END $$;
