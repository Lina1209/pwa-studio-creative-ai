-- Disposable PostgreSQL 17 tests using the reviewed live trigger-function bodies.
-- This fixture is synthetic: it validates PostgreSQL trigger semantics, not Supabase Auth internals.

\set ON_ERROR_STOP on

CREATE ROLE anon NOLOGIN;
CREATE ROLE authenticated NOLOGIN;
CREATE SCHEMA auth;

CREATE TABLE auth.users (
  id uuid PRIMARY KEY,
  email text,
  raw_user_meta_data jsonb NOT NULL DEFAULT '{}'::jsonb
);
CREATE TABLE public.profiles (
  id uuid PRIMARY KEY,
  email text,
  display_name text
);

-- Body copied from the read-only live catalog inspection.
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public'
AS $function$
BEGIN
  INSERT INTO public.profiles (id, email, display_name)
  VALUES (
    NEW.id,
    NEW.email,
    COALESCE(NEW.raw_user_meta_data ->> 'display_name', '')
  )
  ON CONFLICT (id) DO NOTHING;
  RETURN NEW;
END;
$function$;

CREATE TRIGGER on_auth_user_created
AFTER INSERT ON auth.users
FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- Assert signup trigger creates the profile and maps the display name.
INSERT INTO auth.users(id,email,raw_user_meta_data)
VALUES ('11111111-1111-4111-8111-111111111111','owner@example.test','{"display_name":"Studio Owner"}');
DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM public.profiles
    WHERE id='11111111-1111-4111-8111-111111111111'
      AND email='owner@example.test'
      AND display_name='Studio Owner'
  ) THEN
    RAISE EXCEPTION 'handle_new_user did not create the expected profile';
  END IF;
END $$;

-- A profile may pre-exist for an identity (for example, provisioned by an
-- trusted workflow). The signup trigger must preserve it via ON CONFLICT DO NOTHING.
INSERT INTO public.profiles(id,email,display_name)
VALUES ('22222222-2222-4222-8222-222222222222','preexisting@example.test','Pre-existing');
INSERT INTO auth.users(id,email,raw_user_meta_data)
VALUES ('22222222-2222-4222-8222-222222222222','auth@example.test','{"display_name":"From Auth"}');
DO $$
BEGIN
  IF (SELECT count(*) FROM public.profiles WHERE id='22222222-2222-4222-8222-222222222222') <> 1
     OR (SELECT email FROM public.profiles WHERE id='22222222-2222-4222-8222-222222222222') <> 'preexisting@example.test'
     OR (SELECT display_name FROM public.profiles WHERE id='22222222-2222-4222-8222-222222222222') <> 'Pre-existing' THEN
    RAISE EXCEPTION 'handle_new_user did not preserve the pre-existing profile on conflict';
  END IF;
END $$;

-- Body copied from the read-only live catalog inspection.
CREATE OR REPLACE FUNCTION public.rls_auto_enable()
RETURNS event_trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'pg_catalog'
AS $function$
DECLARE
  cmd record;
  tbl name;
BEGIN
  FOR cmd IN
    SELECT *
    FROM pg_event_trigger_ddl_commands()
    WHERE command_tag IN ('CREATE TABLE', 'CREATE TABLE AS', 'SELECT INTO')
      AND object_type IN ('table','partitioned table')
  LOOP
    IF cmd.schema_name IS NOT NULL
       AND cmd.schema_name IN ('public')
       AND cmd.schema_name NOT IN ('pg_catalog','information_schema')
       AND cmd.schema_name NOT LIKE 'pg_toast%'
       AND cmd.schema_name NOT LIKE 'pg_temp%' THEN
      BEGIN
        SELECT c.relname INTO tbl FROM pg_catalog.pg_class c WHERE c.oid = cmd.objid;
        EXECUTE format('alter table if exists %I.%I enable row level security', cmd.schema_name, tbl);
        RAISE LOG 'rls_auto_enable: enabled RLS on %', cmd.object_identity;
      EXCEPTION
        WHEN OTHERS THEN
          RAISE LOG 'rls_auto_enable: failed to enable RLS on %', cmd.object_identity;
      END;
    ELSE
      RAISE LOG 'rls_auto_enable: skip % (either system schema or not in enforced list: %.)', cmd.object_identity, cmd.schema_name;
    END IF;
  END LOOP;
END;
$function$;

CREATE EVENT TRIGGER ensure_rls
ON ddl_command_end
WHEN TAG IN ('CREATE TABLE')
EXECUTE FUNCTION public.rls_auto_enable();

CREATE TABLE public.trigger_created_table (id bigint PRIMARY KEY);
CREATE TABLE auth.non_public_table (id bigint PRIMARY KEY);

DO $$
BEGIN
  IF NOT (SELECT relrowsecurity FROM pg_class WHERE oid='public.trigger_created_table'::regclass) THEN
    RAISE EXCEPTION 'ensure_rls did not enable RLS on a new public table';
  END IF;
  IF (SELECT relrowsecurity FROM pg_class WHERE oid='auth.non_public_table'::regclass) THEN
    RAISE EXCEPTION 'ensure_rls unexpectedly enabled RLS outside public schema';
  END IF;
END $$;

-- Trigger-returning functions are not ordinary RPC-callable functions.
DO $$
BEGIN
  BEGIN
    PERFORM public.handle_new_user();
    RAISE EXCEPTION 'trigger function was directly callable';
  EXCEPTION WHEN feature_not_supported THEN
    NULL;
  END;
  BEGIN
    PERFORM public.rls_auto_enable();
    RAISE EXCEPTION 'event-trigger function was directly callable';
  EXCEPTION WHEN feature_not_supported THEN
    NULL;
  END;
END $$;

SELECT 'PASS: signup profile trigger, pre-existing profile conflict handling, public-table RLS event trigger, non-public exclusion, non-RPC trigger semantics' AS result;
