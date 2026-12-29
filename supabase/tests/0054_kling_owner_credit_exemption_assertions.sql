-- Verify that Kling binds the owner exemption to the same financial snapshot
-- consumed by reserve_creative_job_financials. Provider spend is reserved by that
-- shared RPC and is intentionally not skipped by this admission function.
do $$
declare
  v_definition text;
  v_signature constant text := 'public.admit_kling_video_generation_job(uuid,uuid,uuid,uuid,bigint,text,numeric,jsonb)';
begin
  select pg_catalog.pg_get_functiondef(v_signature::regprocedure) into v_definition;
  if position('owner_credit_exempt' in v_definition) = 0
     or position('reserve_creative_job_financials' in v_definition) = 0
     or not has_function_privilege('service_role', v_signature, 'EXECUTE') then
    raise exception 'kling_owner_exemption_financial_binding_missing';
  end if;
  if has_function_privilege('authenticated', v_signature, 'EXECUTE')
     or has_function_privilege('anon', v_signature, 'EXECUTE') then
    raise exception 'kling_admission_rpc_exposed_to_client_role';
  end if;
end $$;
