\set ON_ERROR_STOP on

-- Feature-only attachment foundation checks. Runs only on disposable CI PostgreSQL.
do $$
declare
  v_default text;
  v_not_null boolean;
  v_rls boolean;
begin
  if to_regclass('public.character_reference_attach_receipts') is null then
    raise exception 'attach receipt table was not created';
  end if;

  select pg_get_expr(d.adbin, d.adrelid)
    into v_default
  from pg_attribute a
  join pg_class c on c.oid = a.attrelid
  join pg_namespace n on n.oid = c.relnamespace
  left join pg_attrdef d on d.adrelid = c.oid and d.adnum = a.attnum
  where n.nspname = 'public'
    and c.relname = 'media_assets'
    and a.attname = 'attachment_status'
    and not a.attisdropped;

  if v_default is distinct from '''staged''::text' then
    raise exception 'media_assets.attachment_status default mismatch: %', v_default;
  end if;

  select a.attnotnull
    into v_not_null
  from pg_attribute a
  where a.attrelid = 'public.media_assets'::regclass
    and a.attname = 'attachment_status'
    and not a.attisdropped;

  if v_not_null is distinct from true then
    raise exception 'attachment_status must be NOT NULL';
  end if;

  select c.relrowsecurity
    into v_rls
  from pg_class c
  where c.oid = 'public.character_reference_attach_receipts'::regclass;

  if v_rls is distinct from true then
    raise exception 'receipt table RLS must be enabled';
  end if;

  if has_table_privilege('authenticated', 'public.character_reference_attach_receipts', 'SELECT')
     or has_table_privilege('authenticated', 'public.character_reference_attach_receipts', 'INSERT')
     or has_table_privilege('anon', 'public.character_reference_attach_receipts', 'SELECT')
     or has_table_privilege('anon', 'public.character_reference_attach_receipts', 'INSERT') then
    raise exception 'browser roles must not access attach receipts';
  end if;

  if not has_table_privilege('service_role', 'public.character_reference_attach_receipts', 'SELECT')
     or not has_table_privilege('service_role', 'public.character_reference_attach_receipts', 'INSERT') then
    raise exception 'service_role must have receipt table access';
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_attachment_status_check'
  ) then
    raise exception 'attachment lifecycle constraint is missing';
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_attachment_metadata_shape'
  ) then
    raise exception 'attachment metadata shape constraint is missing';
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.character_reference_attach_receipts'::regclass
      and conname = 'character_reference_attach_receipts_owner_operation_unique'
  ) then
    raise exception 'owner/operation idempotency constraint is missing';
  end if;
end
$$;

-- Existing rows are deliberately quarantined, never guessed to be attached.
do $$
begin
  if exists (
    select 1 from public.media_assets
    where attachment_status is distinct from 'reconciliation_required'
  ) then
    raise exception 'pre-existing media rows must be quarantined for explicit reconciliation';
  end if;
end
$$;

select '0027 character reference attachment foundation: PASS' as result;
