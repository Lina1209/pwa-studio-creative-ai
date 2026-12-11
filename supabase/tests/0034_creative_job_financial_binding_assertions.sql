-- Contract assertions for the durable creative-job financial binding.
do $$
declare
  v_rls boolean;
begin
  if to_regclass('public.creative_job_financial_links') is null then
    raise exception 'creative_job_financial_links_missing';
  end if;

  select c.relrowsecurity into v_rls
  from pg_catalog.pg_class c
  join pg_catalog.pg_namespace n on n.oid=c.relnamespace
  where n.nspname='public' and c.relname='creative_job_financial_links';
  if v_rls is distinct from true then
    raise exception 'creative_job_financial_links_rls_not_enabled';
  end if;

  if to_regprocedure('public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)') is null then
    raise exception 'creative_job_reservation_rpc_missing';
  end if;
  if to_regprocedure('public.finish_creative_job_financials(uuid,text,numeric,text,text)') is null then
    raise exception 'creative_job_finalization_rpc_signature_missing';
  end if;

  if not exists (
    select 1 from pg_catalog.pg_proc p
    where p.oid=to_regprocedure('public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)')
      and p.prosecdef=true
      and coalesce(array_to_string(p.proconfig, ','), '') like '%search_path=%'
  ) then
    raise exception 'creative_job_reservation_rpc_must_be_secure_definer_with_fixed_search_path';
  end if;
  if not exists (
    select 1 from pg_catalog.pg_proc p
    where p.oid=to_regprocedure('public.finish_creative_job_financials(uuid,text,numeric,text,text)')
      and p.prosecdef=true
      and coalesce(array_to_string(p.proconfig, ','), '') like '%search_path=%'
  ) then
    raise exception 'creative_job_finalization_rpc_must_be_secure_definer_with_fixed_search_path';
  end if;

  if not has_function_privilege(
    'service_role',
    'public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)',
    'EXECUTE'
  ) then
    raise exception 'service_role_cannot_reserve_creative_financials';
  end if;
  if has_function_privilege(
    'authenticated',
    'public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)',
    'EXECUTE'
  ) then
    raise exception 'authenticated_can_reserve_creative_financials';
  end if;
  if has_function_privilege(
    'anon',
    'public.finish_creative_job_financials(uuid,text,numeric,text,text)',
    'EXECUTE'
  ) then
    raise exception 'anon_can_finalize_creative_financials';
  end if;

  if not exists (
    select 1 from information_schema.columns
    where table_schema='public' and table_name='creative_job_financial_links'
      and column_name='cost_basis'
  ) then
    raise exception 'creative_cost_basis_column_missing';
  end if;
end $$;
