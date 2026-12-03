\set ON_ERROR_STOP on
-- Verify private bucket metadata and per-owner object isolation.
DO $$
BEGIN
 IF (SELECT count(*) FROM storage.buckets WHERE NOT public) <> 2 THEN RAISE EXCEPTION 'both studio buckets must remain private'; END IF;
 IF (SELECT file_size_limit FROM storage.buckets WHERE id='studio-media') <> 104857600 THEN RAISE EXCEPTION 'studio-media size limit mismatch'; END IF;
 IF (SELECT file_size_limit FROM storage.buckets WHERE id='studio-exports') <> 1073741824 THEN RAISE EXCEPTION 'studio-exports size limit mismatch'; END IF;
 IF EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='storage' AND tablename='objects' AND policyname ILIKE '%studio-exports%') THEN
  RAISE EXCEPTION 'studio-exports must not have direct user object policies';
 END IF;
END $$;
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',false);
DO $$
BEGIN
 IF (SELECT count(*) FROM storage.objects WHERE bucket_id='studio-media') <> 1 THEN RAISE EXCEPTION 'user A can see another owner media'; END IF;
 IF (SELECT count(*) FROM storage.objects WHERE bucket_id='studio-exports') <> 0 THEN RAISE EXCEPTION 'user can read private exports bucket'; END IF;
END $$;
INSERT INTO storage.objects(bucket_id,name) VALUES
 ('studio-media','00000000-0000-4000-8000-000000000001/uploads/allowed.png');
DO $$
BEGIN
 BEGIN
  INSERT INTO storage.objects(bucket_id,name) VALUES
   ('studio-media','00000000-0000-4000-8000-000000000002/uploads/denied.png');
  RAISE EXCEPTION 'cross-owner storage insert unexpectedly succeeded';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
 BEGIN
  INSERT INTO storage.objects(bucket_id,name) VALUES
   ('studio-exports','00000000-0000-4000-8000-000000000001/exports/denied.mp4');
  RAISE EXCEPTION 'direct export upload unexpectedly succeeded';
 EXCEPTION WHEN insufficient_privilege THEN NULL;
 END;
END $$;
RESET ROLE;
SELECT 'creative-core Storage contract checks passed' AS result;
