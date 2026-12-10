-- Static security/schema assertions for migration 0031.
do $$
declare
  v_proc regprocedure;
begin
  if to_regprocedure('public.expire_studio_credit_lots(integer)') is null then
    raise exception 'missing_expiry_rpc';
  end if;
  if to_regprocedure('public.refund_studio_credit_reservation(uuid,uuid,text,text)') is null then
    raise exception 'missing_refund_rpc';
  end if;
  if not exists (
    select 1 from pg_class c join pg_namespace n on n.oid=c.relnamespace
    where n.nspname='public' and c.relname='credit_refunds' and c.relrowsecurity
  ) then raise exception 'credit_refunds_rls_not_enabled'; end if;

  v_proc := 'public.expire_studio_credit_lots(integer)'::regprocedure;
  if has_function_privilege('anon', v_proc, 'EXECUTE')
     or has_function_privilege('authenticated', v_proc, 'EXECUTE')
     or not has_function_privilege('service_role', v_proc, 'EXECUTE') then
    raise exception 'expiry_rpc_grants_invalid';
  end if;

  v_proc := 'public.refund_studio_credit_reservation(uuid,uuid,text,text)'::regprocedure;
  if has_function_privilege('anon', v_proc, 'EXECUTE')
     or has_function_privilege('authenticated', v_proc, 'EXECUTE')
     or not has_function_privilege('service_role', v_proc, 'EXECUTE') then
    raise exception 'refund_rpc_grants_invalid';
  end if;

  if not exists (
    select 1 from pg_indexes
    where schemaname='public' and tablename='credit_refunds'
      and indexdef ilike '%UNIQUE%reservation_id%'
  ) then raise exception 'refund_reservation_unique_constraint_missing'; end if;

  if not exists (
    select 1 from pg_trigger t join pg_class c on c.oid=t.tgrelid
    join pg_namespace n on n.oid=c.relnamespace
    where n.nspname='public' and c.relname='credit_ledger'
      and t.tgname='credit_ledger_no_update' and not t.tgisinternal
  ) then raise exception 'immutable_credit_ledger_trigger_missing'; end if;
end $$;
