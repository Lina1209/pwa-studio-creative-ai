do $assert$
declare
  v_signature regprocedure := to_regprocedure(
    'public.admit_speech_generation_job(uuid,uuid,text,text,text,text,uuid,boolean)'
  );
  v_definition text;
begin
  if v_signature is null then raise exception 'speech_admission_rpc_missing'; end if;
  select pg_catalog.pg_get_functiondef(v_signature) into v_definition;
  if position('reserve_creative_job_financials' in v_definition)=0
     or position('speech_generation' in v_definition)=0
     or position('provider_enabled' in v_definition)=0
     or position('owner_credit_exempt' in v_definition)=0
     or position('provider_submission_state' in v_definition)=0 then
    raise exception 'speech_admission_financial_binding_incomplete';
  end if;
  if not has_function_privilege('service_role',v_signature,'EXECUTE')
     or has_function_privilege('authenticated',v_signature,'EXECUTE')
     or has_function_privilege('anon',v_signature,'EXECUTE') then
    raise exception 'speech_admission_rpc_privileges_invalid';
  end if;
  if not exists (
    select 1 from pg_class c
    join pg_namespace n on n.oid=c.relnamespace
    where n.nspname='public' and c.relname='speech_generation_quotes'
      and c.relrowsecurity
  ) then raise exception 'speech_quotes_rls_missing'; end if;
end;
$assert$;
