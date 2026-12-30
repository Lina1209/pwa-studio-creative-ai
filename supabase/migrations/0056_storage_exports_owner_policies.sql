-- Restore authenticated owner-scoped access to private studio exports.
-- Object keys must start with the authenticated user's UUID.
-- Bucket privacy is established by migration 0002_storage_and_moderation.sql.

drop policy if exists "Users read own studio exports" on storage.objects;
create policy "Users read own studio exports" on storage.objects
for select to authenticated
using (
  bucket_id = 'studio-exports'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users upload own studio exports" on storage.objects;
create policy "Users upload own studio exports" on storage.objects
for insert to authenticated
with check (
  bucket_id = 'studio-exports'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users update own studio exports" on storage.objects;
create policy "Users update own studio exports" on storage.objects
for update to authenticated
using (
  bucket_id = 'studio-exports'
  and (storage.foldername(name))[1] = auth.uid()::text
)
with check (
  bucket_id = 'studio-exports'
  and (storage.foldername(name))[1] = auth.uid()::text
);

drop policy if exists "Users delete own studio exports" on storage.objects;
create policy "Users delete own studio exports" on storage.objects
for delete to authenticated
using (
  bucket_id = 'studio-exports'
  and (storage.foldername(name))[1] = auth.uid()::text
);
