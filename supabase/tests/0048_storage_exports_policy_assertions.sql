-- Regression guard for private studio-exports access.
-- This assertion verifies the migration chain retains the required
-- owner-scoped policies and the bucket remains private.

do $body$
declare
  v_policy_count integer;
  v_public boolean;
begin
  select public into v_public
  from storage.buckets
  where id = 'studio-exports';

  if v_public is distinct from false then
    raise exception 'studio_exports_bucket_must_remain_private';
  end if;

  select count(*) into v_policy_count
  from pg_policies
  where schemaname = 'storage'
    and tablename = 'objects'
    and policyname in (
      'Users read own studio exports',
      'Users upload own studio exports',
      'Users update own studio exports',
      'Users delete own studio exports'
    );

  if v_policy_count <> 4 then
    raise exception 'studio_exports_owner_policy_set_incomplete';
  end if;

  if exists (
    select 1
    from pg_policies
    where schemaname = 'storage'
      and tablename = 'objects'
      and policyname in (
        'Users read own studio exports',
        'Users upload own studio exports',
        'Users update own studio exports',
        'Users delete own studio exports'
      )
      and (
        not ('authenticated' = any(roles))
        or 'anon' = any(roles)
        or (policyname = 'Users read own studio exports' and cmd <> 'SELECT')
        or (policyname = 'Users upload own studio exports' and cmd <> 'INSERT')
        or (policyname = 'Users update own studio exports' and cmd <> 'UPDATE')
        or (policyname = 'Users delete own studio exports' and cmd <> 'DELETE')
        or (
          cmd <> 'INSERT'
          and (
            coalesce(qual, '') !~* 'studio-exports'
            or coalesce(qual, '') !~* 'auth[.]uid'
            or coalesce(qual, '') !~* 'foldername'
          )
        )
        or (
          cmd in ('INSERT', 'UPDATE')
          and (
            coalesce(with_check, '') !~* 'studio-exports'
            or coalesce(with_check, '') !~* 'auth[.]uid'
            or coalesce(with_check, '') !~* 'foldername'
          )
        )
      )
  ) then
    raise exception 'studio_exports_owner_policy_expression_invalid';
  end if;

  if not exists (
    select 1 from pg_policies
    where schemaname = 'storage'
      and tablename = 'objects'
      and policyname = 'Users upload own studio exports'
      and cmd = 'INSERT'
      and coalesce(with_check, '') <> ''
  ) then
    raise exception 'studio_exports_insert_policy_missing_with_check';
  end if;

  if not exists (
    select 1 from pg_policies
    where schemaname = 'storage'
      and tablename = 'objects'
      and policyname = 'Users update own studio exports'
      and cmd = 'UPDATE'
      and coalesce(with_check, '') <> ''
  ) then
    raise exception 'studio_exports_update_policy_missing_with_check';
  end if;
end
$body$;
