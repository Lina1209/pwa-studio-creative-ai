-- Stage-1 synthetic creative-core fixture. PostgreSQL 17 only.
-- Disposable CI database; NEVER run against Supabase or production.
\set ON_ERROR_STOP on
DO $$ BEGIN CREATE ROLE anon NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE authenticated NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
DO $$ BEGIN CREATE ROLE service_role NOLOGIN BYPASSRLS; EXCEPTION WHEN duplicate_object THEN NULL; END $$;
CREATE SCHEMA IF NOT EXISTS auth;
CREATE TABLE auth.users (id uuid PRIMARY KEY);
CREATE OR REPLACE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
GRANT USAGE ON SCHEMA auth TO authenticated, service_role;
GRANT EXECUTE ON FUNCTION auth.uid() TO authenticated, service_role;

CREATE TABLE public.profiles (
 id uuid PRIMARY KEY REFERENCES auth.users(id),
 email text,
 display_name text,
 avatar_url text,
 role text NOT NULL DEFAULT 'creator' CHECK (role IN ('admin','creator')),
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.projects (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL REFERENCES auth.users(id),
 title text NOT NULL,
 description text,
 project_type text DEFAULT 'video',
 status text DEFAULT 'draft',
 settings jsonb NOT NULL DEFAULT '{}'::jsonb,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.scenes (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 project_id uuid NOT NULL REFERENCES public.projects(id),
 owner_id uuid NOT NULL REFERENCES auth.users(id),
 title text,
 scene_number integer NOT NULL DEFAULT 1,
 script text,
 visual_prompt text,
 duration_seconds integer DEFAULT 10,
 settings jsonb NOT NULL DEFAULT '{}'::jsonb,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.media_assets (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL REFERENCES auth.users(id),
 project_id uuid REFERENCES public.projects(id),
 file_name text NOT NULL,
 file_type text,
 storage_path text,
 metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.characters (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL REFERENCES auth.users(id),
 name text NOT NULL,
 description text,
 avatar_url text,
 reference_data jsonb NOT NULL DEFAULT '{}'::jsonb,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.studio_prompts (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL REFERENCES auth.users(id),
 title text NOT NULL,
 content text NOT NULL,
 category text,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.voice_profiles (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 owner_id uuid NOT NULL REFERENCES auth.users(id),
 name text NOT NULL,
 language text,
 voice_type text,
 settings jsonb NOT NULL DEFAULT '{}'::jsonb,
 created_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_projects_owner ON public.projects(owner_id);
CREATE INDEX projects_owner_type_updated_idx ON public.projects(owner_id,project_type,updated_at DESC);
CREATE INDEX idx_scenes_owner ON public.scenes(owner_id);
CREATE INDEX idx_scenes_project ON public.scenes(project_id);
CREATE INDEX idx_media_owner ON public.media_assets(owner_id);
CREATE INDEX idx_characters_owner ON public.characters(owner_id);
CREATE INDEX idx_prompts_owner ON public.studio_prompts(owner_id);
CREATE INDEX idx_voices_owner ON public.voice_profiles(owner_id);

DO $$
DECLARE t text;
BEGIN
 FOREACH t IN ARRAY ARRAY['profiles','projects','scenes','media_assets','characters','studio_prompts','voice_profiles'] LOOP
  EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY',t);
 END LOOP;
END $$;
CREATE POLICY profiles_select ON public.profiles FOR SELECT TO authenticated
 USING (id=auth.uid());
CREATE POLICY profiles_update ON public.profiles FOR UPDATE TO authenticated
 USING (id=auth.uid()) WITH CHECK (id=auth.uid());
CREATE POLICY projects_owner ON public.projects FOR ALL TO authenticated
 USING (owner_id=auth.uid()) WITH CHECK (owner_id=auth.uid());
CREATE POLICY scenes_owner ON public.scenes FOR ALL TO authenticated
 USING (owner_id=auth.uid()) WITH CHECK (owner_id=auth.uid());
CREATE POLICY media_assets_owner ON public.media_assets FOR ALL TO authenticated
 USING (owner_id=auth.uid()) WITH CHECK (owner_id=auth.uid());
CREATE POLICY characters_owner ON public.characters FOR ALL TO authenticated
 USING (owner_id=auth.uid()) WITH CHECK (owner_id=auth.uid());
CREATE POLICY studio_prompts_owner ON public.studio_prompts FOR ALL TO authenticated
 USING (owner_id=auth.uid()) WITH CHECK (owner_id=auth.uid());
CREATE POLICY voice_profiles_owner ON public.voice_profiles FOR ALL TO authenticated
 USING (owner_id=auth.uid()) WITH CHECK (owner_id=auth.uid());
GRANT SELECT,UPDATE ON public.profiles TO authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON public.projects,public.scenes,public.media_assets,
 public.characters,public.studio_prompts,public.voice_profiles TO authenticated;
GRANT ALL ON public.profiles,public.projects,public.scenes,public.media_assets,
 public.characters,public.studio_prompts,public.voice_profiles TO service_role;

-- Synthetic identities and rows only. These values are fixed test fixtures.
INSERT INTO auth.users(id) VALUES
 ('00000000-0000-4000-8000-000000000001'),
 ('00000000-0000-4000-8000-000000000002');
INSERT INTO public.profiles(id,display_name) VALUES
 ('00000000-0000-4000-8000-000000000001','Fixture owner A'),
 ('00000000-0000-4000-8000-000000000002','Fixture owner B');
INSERT INTO public.projects(id,owner_id,title) VALUES
 ('10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001','Owner A project'),
 ('10000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000002','Owner B project');
INSERT INTO public.scenes(project_id,owner_id,title) VALUES
 ('10000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001','Owner A scene');
INSERT INTO public.media_assets(owner_id,file_name) VALUES
 ('00000000-0000-4000-8000-000000000001','fixture-a.png');
INSERT INTO public.characters(owner_id,name) VALUES
 ('00000000-0000-4000-8000-000000000001','Fixture character');
INSERT INTO public.studio_prompts(owner_id,title,content) VALUES
 ('00000000-0000-4000-8000-000000000001','Fixture prompt','synthetic only');
INSERT INTO public.voice_profiles(owner_id,name) VALUES
 ('00000000-0000-4000-8000-000000000001','Fixture voice');
