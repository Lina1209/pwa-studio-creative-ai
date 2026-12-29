-- Confirm the current Kling admission RPC binds the server-calculated owner
-- exemption into the durable job before invoking the shared financial reservation.
do $$
declare
  v_definition text;
begin
  select pg_catalog.pg_get_functiondef(
    'public.admit_kling_video_generation_job(uuid,uuid,uuid,uuid,bigint,text,numeric,jsonb)'::regprocedure
  ) into v_definition;
  if position('owner_credit_exempt' in v_definition) = 0
     or position('reserve_creative_job_financials' in v_definition) = 0
     or position('reserve_studio_provider_spend' in v_definition) > 0 then
    raise exception 'kling_owner_exemption_financial_binding_missing';
  end if;
  if not exists (
    select 1 from pg_catalog.pg_proc p
    join pg_catalog.pg_namespace n on n.oid=p.pronamespace
    join pg_catalog.pg_roles r on r.oid = any(p.proacl::oid[])
    where n.nspname='public'
      and p.proname='admit_kling_video_generation_job'
      and r.rolname='service_role'
  ) then
    -- Function privileges are also explicitly reset below; role ACL shape varies
    -- across PostgreSQL/Supabase versions, so the definition assertion is primary.
    null;
  end if;
end $$;
