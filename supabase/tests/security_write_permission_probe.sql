-- Disposable security probe: records whether authenticated clients can mutate
-- server-owned fields. This is diagnostic, not a production migration.
\set ON_ERROR_STOP on

\echo '=== Privilege catalog ==='
SELECT
  has_table_privilege('authenticated', 'public.generation_jobs', 'UPDATE') AS generation_jobs_update,
  has_table_privilege('authenticated', 'public.media_assets', 'INSERT') AS media_assets_insert,
  has_table_privilege('authenticated', 'public.media_assets', 'UPDATE') AS media_assets_update,
  has_table_privilege('authenticated', 'public.media_assets', 'DELETE') AS media_assets_delete,
  has_column_privilege('authenticated', 'public.user_reports', 'status', 'INSERT') AS report_status_insert,
  has_column_privilege('authenticated', 'public.user_reports', 'moderator_note', 'INSERT') AS report_note_insert,
  has_column_privilege('authenticated', 'public.user_reports', 'reviewed_by', 'INSERT') AS report_reviewer_insert,
  has_column_privilege('authenticated', 'public.user_reports', 'reviewed_at', 'INSERT') AS report_reviewed_at_insert;

\echo '=== Storage policies mentioning exports ==='
SELECT policyname, cmd, qual, with_check
FROM pg_policies
WHERE schemaname = 'storage' AND tablename = 'objects'
  AND (coalesce(qual, '') ILIKE '%studio-exports%'
       OR coalesce(with_check, '') ILIKE '%studio-exports%')
ORDER BY policyname;

\echo '=== Authenticated write probe (all actions isolated in disposable DB) ==='
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub', '10000000-0000-0000-0000-000000000001', false);

INSERT INTO public.generation_jobs (
  id, owner_id, kind, prompt, status, confirmation_required
) VALUES (
  '60000000-0000-0000-0000-000000000001',
  auth.uid(), 'image', 'Security probe job', 'awaiting_confirmation', true
);

-- If this succeeds, a client can mark a job successful and write provider cost.
UPDATE public.generation_jobs
SET status = 'succeeded',
    confirmed_at = now(),
    confirmation_required = false,
    actual_cost_usd = 0.000001,
    provider_job_id = 'client-controlled-probe'
WHERE id = '60000000-0000-0000-0000-000000000001';

INSERT INTO public.media_assets (
  id, owner_id, kind, bucket_id, object_path, mime_type, file_size_bytes,
  file_name, file_type, storage_path
) VALUES (
  '61000000-0000-0000-0000-000000000001',
  auth.uid(), 'image', 'studio-media',
  auth.uid()::text || '/security-probe.png', 'image/png', 12,
  'security-probe.png', 'image/png',
  auth.uid()::text || '/security-probe.png'
);

UPDATE public.media_assets
SET metadata = '{"client_write_probe":true}'::jsonb
WHERE id = '61000000-0000-0000-0000-000000000001';

DELETE FROM public.media_assets
WHERE id = '61000000-0000-0000-0000-000000000001';

INSERT INTO public.user_reports (
  reporter_user_id, reported_user_id, category, description,
  status, moderator_note, reviewed_by, reviewed_at
) VALUES (
  auth.uid(), auth.uid(), 'other', 'Permission probe with moderator fields',
  'resolved', 'CLIENT-CONTROLLED-PROBE', auth.uid(), now()
);

RESET ROLE;

\echo 'Probe completed: successful writes above demonstrate current authenticated write surface.'
