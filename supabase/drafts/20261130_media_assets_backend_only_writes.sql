-- PWA Studio — proposed media_assets backend-only write boundary
-- STATUS: DRAFT ONLY. DO NOT APPLY TO PRODUCTION before backend API cutover.
-- This migration intentionally changes client permissions and can break legacy
-- clients that still write media_assets directly. See the companion hardening plan.
begin;

-- Keep authenticated owner-scoped reads; all writes move to trusted backend code.
-- Replace the entire current policy set rather than assuming the live policy name.
do $$
declare policy_record record;
begin
  for policy_record in
    select policyname from pg_policies
    where schemaname = 'public' and tablename = 'media_assets'
  loop
    execute format('drop policy %I on public.media_assets', policy_record.policyname);
  end loop;
end $$;

create policy "Users read own media assets" on public.media_assets
  for select to authenticated
  using (owner_id = auth.uid());

revoke insert, update, delete on table public.media_assets from public, anon, authenticated;
grant select on table public.media_assets to authenticated;
grant select, insert, update, delete on table public.media_assets to service_role;

-- Guard against an accidental remaining authenticated write policy or privilege.
do $$
begin
  if has_table_privilege('authenticated','public.media_assets','INSERT')
     or has_table_privilege('authenticated','public.media_assets','UPDATE')
     or has_table_privilege('authenticated','public.media_assets','DELETE') then
    raise exception 'authenticated still has media_assets write privileges';
  end if;
  if not has_table_privilege('authenticated','public.media_assets','SELECT') then
    raise exception 'authenticated lost media_assets read privilege';
  end if;
  if not has_table_privilege('service_role','public.media_assets','INSERT')
     or not has_table_privilege('service_role','public.media_assets','UPDATE')
     or not has_table_privilege('service_role','public.media_assets','DELETE') then
    raise exception 'service_role lacks media_assets backend write privileges';
  end if;
end $$;
commit;
