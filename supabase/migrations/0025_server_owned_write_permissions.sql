-- Restrict client writes to server-owned generation and media records.
-- The backend uses the service_role key for provider state, costs and storage metadata.
revoke insert, update, delete on public.generation_jobs from authenticated;
grant select on public.generation_jobs to authenticated;
grant select, insert, update, delete on public.generation_jobs to service_role;

revoke insert, update, delete on public.media_assets from authenticated;
grant select on public.media_assets to authenticated;
grant select, insert, update, delete on public.media_assets to service_role;

-- Reports may be submitted by users, but moderation decisions are server-owned.
revoke insert on public.user_reports from authenticated;
grant insert (
  reporter_user_id,
  reported_user_id,
  category,
  description,
  content_reference
) on public.user_reports to authenticated;
grant select, insert, update, delete on public.user_reports to service_role;
