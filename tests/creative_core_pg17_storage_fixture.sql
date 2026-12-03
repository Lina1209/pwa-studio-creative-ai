\set ON_ERROR_STOP on
-- Synthetic approximation of the live Supabase Storage boundary.
-- Disposable PostgreSQL 17 CI only; does not connect to Supabase Storage.

CREATE SCHEMA storage;
CREATE OR REPLACE FUNCTION storage.foldername(object_name text)
RETURNS text[] LANGUAGE sql IMMUTABLE AS
'SELECT (string_to_array(object_name,''/''))[1:array_length(string_to_array(object_name,''/''),1)-1]';

CREATE TABLE storage.buckets (
 id text PRIMARY KEY,
 name text NOT NULL,
 public boolean NOT NULL DEFAULT false,
 file_size_limit bigint,
 allowed_mime_types text[]
);
CREATE TABLE storage.objects (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 bucket_id text NOT NULL REFERENCES storage.buckets(id) ON DELETE CASCADE,
 name text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(bucket_id,name)
);
ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;

INSERT INTO storage.buckets(id,name,public,file_size_limit,allowed_mime_types) VALUES
 ('studio-media','studio-media',false,104857600,
  ARRAY['image/jpeg','image/png','image/webp','image/gif','audio/mpeg','audio/mp4','audio/wav','audio/ogg','audio/webm','video/mp4','video/webm','video/quicktime']),
 ('studio-exports','studio-exports',false,1073741824,
  ARRAY['video/mp4','video/quicktime','audio/mpeg','audio/wav','application/x-subrip']);

CREATE POLICY "Users read own studio media" ON storage.objects
 FOR SELECT TO authenticated USING (
  bucket_id='studio-media' AND (storage.foldername(name))[1]=auth.uid()::text
);
CREATE POLICY "Users upload own studio media" ON storage.objects
 FOR INSERT TO authenticated WITH CHECK (
  bucket_id='studio-media' AND (storage.foldername(name))[1]=auth.uid()::text
);
CREATE POLICY "Users update own studio media" ON storage.objects
 FOR UPDATE TO authenticated USING (
  bucket_id='studio-media' AND (storage.foldername(name))[1]=auth.uid()::text
 ) WITH CHECK (
  bucket_id='studio-media' AND (storage.foldername(name))[1]=auth.uid()::text
);
CREATE POLICY "Users delete own studio media" ON storage.objects
 FOR DELETE TO authenticated USING (
  bucket_id='studio-media' AND (storage.foldername(name))[1]=auth.uid()::text
);
GRANT USAGE ON SCHEMA storage TO authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE ON storage.objects TO authenticated;
GRANT SELECT ON storage.buckets TO authenticated;

INSERT INTO storage.objects(bucket_id,name) VALUES
 ('studio-media','00000000-0000-4000-8000-000000000001/uploads/a.png'),
 ('studio-media','00000000-0000-4000-8000-000000000002/uploads/b.png'),
 ('studio-exports','00000000-0000-4000-8000-000000000001/exports/private.mp4');
