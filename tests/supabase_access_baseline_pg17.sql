-- Disposable PostgreSQL 17 contract fixture.
-- This is a deliberately minimal model of the reviewed access boundaries,
-- not a dump of production schema and never a production migration.

\set ON_ERROR_STOP on

CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE ROLE service_role NOLOGIN BYPASSRLS;

CREATE SCHEMA auth;
CREATE SCHEMA storage;
GRANT USAGE ON SCHEMA auth, storage, public TO anon, authenticated, service_role;

CREATE FUNCTION auth.uid() RETURNS uuid
LANGUAGE sql STABLE
AS $$ SELECT nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
GRANT EXECUTE ON FUNCTION auth.uid() TO anon, authenticated, service_role;

CREATE TABLE public.profiles (
  id uuid PRIMARY KEY,
  role text NOT NULL CHECK (role IN ('admin','creator'))
);
CREATE TABLE public.projects (
  id uuid PRIMARY KEY,
  owner_id uuid NOT NULL REFERENCES public.profiles(id),
  title text NOT NULL
);
CREATE TABLE public.ai_usage (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id uuid NOT NULL REFERENCES public.profiles(id),
  provider text NOT NULL,
  model text NOT NULL,
  input_tokens integer CHECK (input_tokens >= 0)
);
-- Server-managed tables mirror the live client-denial boundary.
CREATE TABLE public.admin_audit_log (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, action text NOT NULL);
CREATE TABLE public.kati_realtime_voice_usage (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, user_id uuid NOT NULL REFERENCES public.profiles(id));
CREATE TABLE public.user_suspensions (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, user_id uuid NOT NULL REFERENCES public.profiles(id));
CREATE TABLE storage.buckets (
  id text PRIMARY KEY,
  public boolean NOT NULL DEFAULT false
);
CREATE TABLE storage.objects (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  bucket_id text NOT NULL REFERENCES storage.buckets(id),
  name text NOT NULL
);

INSERT INTO public.profiles(id, role) VALUES
 ('11111111-1111-4111-8111-111111111111','admin'),
 ('22222222-2222-4222-8222-222222222222','creator');
INSERT INTO public.projects(id,owner_id,title) VALUES
 ('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','11111111-1111-4111-8111-111111111111','owner project'),
 ('bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb','22222222-2222-4222-8222-222222222222','creator project');
INSERT INTO public.ai_usage(user_id,provider,model,input_tokens) VALUES
 ('11111111-1111-4111-8111-111111111111','deepseek','flash',10);
INSERT INTO storage.buckets(id,public) VALUES ('studio-media',false),('studio-exports',false);
INSERT INTO storage.objects(bucket_id,name) VALUES
 ('studio-media','11111111-1111-4111-8111-111111111111/photo.png'),
 ('studio-media','22222222-2222-4222-8222-222222222222/other.png'),
 ('studio-exports','11111111-1111-4111-8111-111111111111/export.zip');

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.ai_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kati_realtime_voice_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_suspensions ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage.buckets ENABLE ROW LEVEL SECURITY;
ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;

GRANT SELECT ON public.profiles, public.projects TO authenticated;
GRANT INSERT, SELECT, UPDATE, DELETE ON public.projects TO authenticated;
GRANT SELECT ON storage.buckets, storage.objects TO authenticated;
GRANT INSERT, UPDATE, DELETE ON storage.objects TO authenticated;
GRANT ALL ON public.profiles, public.projects, public.ai_usage,
  public.admin_audit_log, public.kati_realtime_voice_usage, public.user_suspensions TO service_role;
GRANT ALL ON storage.buckets, storage.objects TO service_role;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public, storage TO service_role;

CREATE FUNCTION storage.foldername(object_name text) RETURNS text[]
LANGUAGE sql IMMUTABLE
AS $folder$ SELECT string_to_array(object_name, '/') $folder$;
GRANT EXECUTE ON FUNCTION storage.foldername(text) TO authenticated, service_role;

CREATE POLICY profiles_self_select ON public.profiles
 FOR SELECT TO authenticated USING (id = (SELECT auth.uid()));
CREATE POLICY projects_owner_all ON public.projects
 FOR ALL TO authenticated USING (owner_id = (SELECT auth.uid()))
 WITH CHECK (owner_id = (SELECT auth.uid()));
CREATE POLICY storage_media_owner_select ON storage.objects
 FOR SELECT TO authenticated USING (
   bucket_id = 'studio-media'
   AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
 );
CREATE POLICY storage_media_owner_insert ON storage.objects
 FOR INSERT TO authenticated WITH CHECK (
   bucket_id = 'studio-media'
   AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
 );
CREATE POLICY storage_media_owner_update ON storage.objects
 FOR UPDATE TO authenticated USING (
   bucket_id = 'studio-media'
   AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
 ) WITH CHECK (
   bucket_id = 'studio-media'
   AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
 );
CREATE POLICY storage_media_owner_delete ON storage.objects
 FOR DELETE TO authenticated USING (
   bucket_id = 'studio-media'
   AND (storage.foldername(name))[1] = (SELECT auth.uid())::text
 );

CREATE FUNCTION public.is_admin() RETURNS boolean
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = public
AS $$ SELECT EXISTS (
  SELECT 1 FROM public.profiles
  WHERE id = auth.uid() AND role = 'admin'
) $$;
REVOKE ALL ON FUNCTION public.is_admin() FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION public.is_admin() TO authenticated, service_role;

CREATE FUNCTION public.consume_kati_realtime_session() RETURNS boolean
LANGUAGE sql SECURITY DEFINER
SET search_path = public
AS $$ SELECT true $$;
REVOKE ALL ON FUNCTION public.consume_kati_realtime_session() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.consume_kati_realtime_session() TO service_role;

-- Assertions are deliberately performed as client roles, not table owner.
DO $$
DECLARE n integer;
BEGIN
  PERFORM set_config('request.jwt.claim.sub','11111111-1111-4111-8111-111111111111',false);
  SET LOCAL ROLE authenticated;
  SELECT count(*) INTO n FROM public.projects;
  IF n <> 1 THEN RAISE EXCEPTION 'owner must see exactly one own project, got %', n; END IF;
  IF NOT public.is_admin() THEN RAISE EXCEPTION 'owner admin check should be true'; END IF;
  SELECT count(*) INTO n FROM storage.objects;
  IF n <> 1 THEN RAISE EXCEPTION 'owner must see only own studio-media object, got %', n; END IF;
  IF has_table_privilege(current_user,'public.ai_usage','SELECT') THEN
    RAISE EXCEPTION 'authenticated must not have ai_usage SELECT grant';
  END IF;
  IF has_table_privilege(current_user,'public.profiles','UPDATE')
     OR has_column_privilege(current_user,'public.profiles','role','UPDATE') THEN
    RAISE EXCEPTION 'authenticated must not be able to update profile role';
  END IF;
  IF has_table_privilege(current_user,'public.admin_audit_log','SELECT')
     OR has_table_privilege(current_user,'public.kati_realtime_voice_usage','SELECT')
     OR has_table_privilege(current_user,'public.user_suspensions','SELECT') THEN
    RAISE EXCEPTION 'authenticated must not have SELECT on server-managed tables';
  END IF;
  RESET ROLE;

  PERFORM set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false);
  SET LOCAL ROLE authenticated;
  SELECT count(*) INTO n FROM public.projects;
  IF n <> 1 THEN RAISE EXCEPTION 'creator must see exactly one own project, got %', n; END IF;
  IF public.is_admin() THEN RAISE EXCEPTION 'creator must not pass admin check'; END IF;
  BEGIN
    UPDATE public.profiles SET role='admin'
    WHERE id='22222222-2222-4222-8222-222222222222';
    RAISE EXCEPTION 'creator self-promotion unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;
  SELECT count(*) INTO n FROM storage.objects;
  IF n <> 1 THEN RAISE EXCEPTION 'creator must see only own studio-media object, got %', n; END IF;
  RESET ROLE;

  -- Cross-owner write must be rejected by WITH CHECK.
  PERFORM set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false);
  SET LOCAL ROLE authenticated;
  BEGIN
    INSERT INTO public.projects(id,owner_id,title)
    VALUES ('cccccccc-cccc-4ccc-8ccc-cccccccccccc',
            '11111111-1111-4111-8111-111111111111','forbidden');
    RAISE EXCEPTION 'cross-owner project insert unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;
  RESET ROLE;

  -- Cross-owner Storage writes and exports access must be denied.
  PERFORM set_config('request.jwt.claim.sub','22222222-2222-4222-8222-222222222222',false);
  SET LOCAL ROLE authenticated;
  BEGIN
    INSERT INTO storage.objects(bucket_id,name)
    VALUES ('studio-media','11111111-1111-4111-8111-111111111111/forbidden.png');
    RAISE EXCEPTION 'cross-owner Storage insert unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;
  BEGIN
    INSERT INTO storage.objects(bucket_id,name)
    VALUES ('studio-exports','22222222-2222-4222-8222-222222222222/private.zip');
    RAISE EXCEPTION 'authenticated studio-exports insert unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;
  BEGIN
    UPDATE public.projects SET owner_id='11111111-1111-4111-8111-111111111111'
    WHERE id='bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb';
    RAISE EXCEPTION 'cross-owner project reassignment unexpectedly succeeded';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL;
  END;
  RESET ROLE;

  -- Verify RLS is enabled and exports has no authenticated object policy.
  IF NOT (SELECT relrowsecurity FROM pg_class WHERE oid='public.projects'::regclass)
     OR NOT (SELECT relrowsecurity FROM pg_class WHERE oid='storage.objects'::regclass)
     OR NOT (SELECT relrowsecurity FROM pg_class WHERE oid='public.ai_usage'::regclass) THEN
    RAISE EXCEPTION 'expected RLS to be enabled on protected relations';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname='storage' AND tablename='objects'
      AND roles @> ARRAY['authenticated']::name[]
      AND (qual ILIKE '%studio-exports%' OR with_check ILIKE '%studio-exports%')
  ) THEN
    RAISE EXCEPTION 'studio-exports must not have authenticated policies';
  END IF;

  -- Anonymous and authenticated clients cannot read server-managed tables.
  SET LOCAL ROLE anon;
  IF has_table_privilege(current_user,'public.admin_audit_log','SELECT')
     OR has_table_privilege(current_user,'public.ai_usage','SELECT')
     OR has_table_privilege(current_user,'public.kati_realtime_voice_usage','SELECT')
     OR has_table_privilege(current_user,'public.user_suspensions','SELECT') THEN
    RAISE EXCEPTION 'anon unexpectedly has SELECT on server-managed tables';
  END IF;
  RESET ROLE;

  SET LOCAL ROLE service_role;
  IF NOT has_table_privilege(current_user,'public.admin_audit_log','INSERT')
     OR NOT has_table_privilege(current_user,'public.ai_usage','INSERT')
     OR NOT has_table_privilege(current_user,'public.kati_realtime_voice_usage','INSERT')
     OR NOT has_table_privilege(current_user,'public.user_suspensions','INSERT') THEN
    RAISE EXCEPTION 'service_role should retain server-side INSERT privileges';
  END IF;
  RESET ROLE;

  -- Client cannot call service-only Kati quota function.
  BEGIN
    SET LOCAL ROLE authenticated;
    PERFORM public.consume_kati_realtime_session();
    RAISE EXCEPTION 'authenticated unexpectedly executed service-only quota function';
  EXCEPTION WHEN insufficient_privilege THEN
    RESET ROLE;
  END;
  BEGIN
    SET LOCAL ROLE anon;
    PERFORM public.consume_kati_realtime_session();
    RAISE EXCEPTION 'anon unexpectedly executed service-only quota function';
  EXCEPTION WHEN insufficient_privilege THEN
    RESET ROLE;
  END;

  -- anon cannot call the identity-bound admin helper.
  BEGIN
    SET LOCAL ROLE anon;
    PERFORM public.is_admin();
    RAISE EXCEPTION 'anon unexpectedly executed is_admin';
  EXCEPTION WHEN insufficient_privilege THEN
    RESET ROLE;
  END;

  -- Confirm server role can execute the service-only operation.
  SET LOCAL ROLE service_role;
  IF NOT public.consume_kati_realtime_session() THEN
    RAISE EXCEPTION 'service_role quota function should return true in fixture';
  END IF;
  RESET ROLE;
END $$;

SELECT 'PASS: owner isolation, creator isolation, Storage owner folder, exports denial, AI usage grant boundary, admin identity and service-only quota execute' AS result;
