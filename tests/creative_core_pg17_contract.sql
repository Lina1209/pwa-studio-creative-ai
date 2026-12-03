\set ON_ERROR_STOP on
-- Owner A sees only their own creative records.
SET ROLE authenticated;
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000001',false);
DO $$
BEGIN
 IF (SELECT count(*) FROM public.projects) <> 1 THEN RAISE EXCEPTION 'project owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.scenes) <> 1 THEN RAISE EXCEPTION 'scene owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.media_assets) <> 1 THEN RAISE EXCEPTION 'media owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.characters) <> 1 THEN RAISE EXCEPTION 'character owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.studio_prompts) <> 1 THEN RAISE EXCEPTION 'prompt owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.voice_profiles) <> 1 THEN RAISE EXCEPTION 'voice owner isolation failed'; END IF;
 IF (SELECT count(*) FROM public.profiles) <> 1 THEN RAISE EXCEPTION 'profile self-read failed'; END IF;
END $$;
-- Owner B sees their own project, but no A-owned child or library records.
SELECT set_config('request.jwt.claim.sub','00000000-0000-4000-8000-000000000002',false);
DO $$
BEGIN
 IF (SELECT count(*) FROM public.projects) <> 1 THEN RAISE EXCEPTION 'owner B project read failed'; END IF;
 IF (SELECT count(*) FROM public.scenes) <> 0 THEN RAISE EXCEPTION 'cross-owner scene leak'; END IF;
 IF (SELECT count(*) FROM public.media_assets) <> 0 THEN RAISE EXCEPTION 'cross-owner media leak'; END IF;
 IF (SELECT count(*) FROM public.characters) <> 0 THEN RAISE EXCEPTION 'cross-owner character leak'; END IF;
 IF (SELECT count(*) FROM public.studio_prompts) <> 0 THEN RAISE EXCEPTION 'cross-owner prompt leak'; END IF;
 IF (SELECT count(*) FROM public.voice_profiles) <> 0 THEN RAISE EXCEPTION 'cross-owner voice leak'; END IF;
 IF (SELECT count(*) FROM public.profiles) <> 1 THEN RAISE EXCEPTION 'profile self-read isolation failed'; END IF;
END $$;
-- RLS must be enabled on every table in this stage-1 fixture.
RESET ROLE;
DO $$
BEGIN
 IF (SELECT count(*) FROM pg_tables t JOIN pg_class c ON c.relname=t.tablename
      JOIN pg_namespace n ON n.oid=c.relnamespace AND n.nspname=t.schemaname
      WHERE t.schemaname='public' AND c.relrowsecurity) <> 7 THEN
  RAISE EXCEPTION 'expected RLS on all seven creative-core tables';
 END IF;
END $$;
SELECT 'creative-core PostgreSQL 17 fixture checks passed' AS result;
