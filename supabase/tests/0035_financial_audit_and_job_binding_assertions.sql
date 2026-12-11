-- Behavioral and privilege assertions for migration 0035.
do $$
declare
  v_owner uuid := '95000000-0000-0000-0000-000000000001';
  v_job_provider uuid := '95000000-0000-0000-0000-000000000011';
  v_job_kind uuid := '95000000-0000-0000-0000-000000000012';
  v_job_status uuid := '95000000-0000-0000-0000-000000000013';
  v_job_quote uuid := '95000000-0000-0000-0000-000000000014';
  v_quote uuid;
  v_message text;
  v_fn regprocedure;
  v_original_paid_enabled boolean;
  v_original_gemini_enabled boolean;
  v_original_gemini_daily numeric;
  v_original_gemini_monthly numeric;
begin
  insert into auth.users(id) values (v_owner) on conflict do nothing;

  select paid_generation_enabled into v_original_paid_enabled
    from public.studio_financial_controls where id=true;
  select enabled,daily_limit_usd,monthly_limit_usd
    into v_original_gemini_enabled,v_original_gemini_daily,v_original_gemini_monthly
    from public.studio_provider_budgets where provider='gemini';

  if has_table_privilege('service_role','public.studio_financial_controls','UPDATE') then
    raise exception 'service_role_can_bypass_financial_control_audit';
  end if;
  if has_table_privilege('service_role','public.studio_provider_budgets','UPDATE') then
    raise exception 'service_role_can_bypass_provider_budget_audit';
  end if;
  if not has_table_privilege('service_role','public.studio_financial_controls','SELECT')
     or not has_table_privilege('service_role','public.studio_provider_budgets','SELECT') then
    raise exception 'service_role_financial_read_access_missing';
  end if;

  if has_table_privilege('service_role','public.studio_financial_control_events','INSERT')
     or has_table_privilege('service_role','public.studio_provider_budget_events','INSERT') then
    raise exception 'service_role_can_forge_financial_audit_events';
  end if;
  if not has_table_privilege('service_role','public.studio_financial_control_events','SELECT')
     or not has_table_privilege('service_role','public.studio_provider_budget_events','SELECT') then
    raise exception 'service_role_financial_audit_read_access_missing';
  end if;

  -- The audited SECURITY DEFINER functions must still append events even though
  -- direct service_role INSERT has been revoked.
  perform * from public.set_studio_financial_controls(v_owner,not v_original_paid_enabled,null);
  perform * from public.update_studio_provider_budget('gemini',6,60,true,v_owner);
  if not exists (
    select 1 from public.studio_financial_control_events
    where actor_user_id=v_owner and action='global_switch_changed'
  ) then raise exception 'financial_control_rpc_audit_event_missing'; end if;
  if not exists (
    select 1 from public.studio_provider_budget_events
    where actor_user_id=v_owner and provider='gemini'
  ) then raise exception 'provider_budget_rpc_audit_event_missing'; end if;

  -- Restore the fixture state so later assertions can verify the safe defaults.
  perform * from public.set_studio_financial_controls(v_owner,v_original_paid_enabled,null);
  perform * from public.update_studio_provider_budget(
    'gemini',v_original_gemini_daily,v_original_gemini_monthly,v_original_gemini_enabled,v_owner
  );

  foreach v_fn in array array[
    'public.set_studio_financial_controls(uuid,boolean,jsonb)'::regprocedure,
    'public.update_studio_provider_budget(text,numeric,numeric,boolean,uuid)'::regprocedure,
    'public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)'::regprocedure
  ] loop
    if not exists (
      select 1 from pg_catalog.pg_proc p
      where p.oid=v_fn and p.prosecdef=true
        and coalesce(array_to_string(p.proconfig,','),'') like '%search_path=%'
    ) then raise exception 'financial_rpc_must_be_secure_definer_with_fixed_search_path: %',v_fn; end if;
    if has_function_privilege('authenticated',v_fn,'EXECUTE') then
      raise exception 'authenticated_can_execute_privileged_financial_rpc: %',v_fn;
    end if;
    if not has_function_privilege('service_role',v_fn,'EXECUTE') then
      raise exception 'service_role_cannot_execute_financial_rpc: %',v_fn;
    end if;
  end loop;

  if has_table_privilege('authenticated','public.generation_jobs','UPDATE')
     or has_table_privilege('authenticated','public.generation_jobs','INSERT')
     or has_table_privilege('authenticated','public.generation_jobs','DELETE') then
    raise exception 'authenticated_can_write_server_owned_generation_jobs';
  end if;

  insert into public.generation_jobs(
    id,owner_id,kind,provider,model,status,prompt,settings,confirmation_required,confirmed_at
  ) values
    (v_job_provider,v_owner,'image','gemini','test','processing','valid test prompt',
      jsonb_build_object('quote_id','95000000-0000-0000-0000-000000000101'),true,now()),
    (v_job_kind,v_owner,'image','gemini','test','processing','valid test prompt',
      jsonb_build_object('quote_id','95000000-0000-0000-0000-000000000102'),true,now()),
    (v_job_status,v_owner,'image','gemini','test','awaiting_confirmation','valid test prompt',
      jsonb_build_object('quote_id','95000000-0000-0000-0000-000000000103'),true,null),
    (v_job_quote,v_owner,'image','gemini','test','processing','valid test prompt',
      jsonb_build_object('quote_id','95000000-0000-0000-0000-000000000104'),true,now());

  -- A different provider cannot reserve against a Gemini job.
  begin
    perform * from public.reserve_creative_job_financials(
      v_owner,v_job_provider,'95000000-0000-0000-0000-000000000201',
      '95000000-0000-0000-0000-000000000301','openai',1,'ci-v1',0.01,
      'image_generation','{}'::jsonb
    );
    raise exception 'expected_provider_mismatch_not_raised';
  exception when others then
    get stacked diagnostics v_message = message_text;
    if v_message <> 'creative_generation_job_provider_mismatch' then raise; end if;
  end;

  -- Operation type must map to the persisted generation job kind.
  begin
    perform * from public.reserve_creative_job_financials(
      v_owner,v_job_kind,'95000000-0000-0000-0000-000000000202',
      '95000000-0000-0000-0000-000000000302','gemini',1,'ci-v1',0.01,
      'video_generation','{}'::jsonb
    );
    raise exception 'expected_kind_mismatch_not_raised';
  exception when others then
    get stacked diagnostics v_message = message_text;
    if v_message <> 'creative_generation_job_kind_mismatch' then raise; end if;
  end;

  -- Only a confirmed job in processing state can acquire a new reservation.
  begin
    perform * from public.reserve_creative_job_financials(
      v_owner,v_job_status,'95000000-0000-0000-0000-000000000203',
      '95000000-0000-0000-0000-000000000303','gemini',1,'ci-v1',0.01,
      'image_generation','{}'::jsonb
    );
    raise exception 'expected_job_state_mismatch_not_raised';
  exception when others then
    get stacked diagnostics v_message = message_text;
    if v_message <> 'creative_generation_job_not_confirmed_processing' then raise; end if;
  end;

  -- Quote identity must match the server-created job snapshot.
  begin
    perform * from public.reserve_creative_job_financials(
      v_owner,v_job_quote,'95000000-0000-0000-0000-000000000299',
      '95000000-0000-0000-0000-000000000304','gemini',1,'ci-v1',0.01,
      'image_generation','{}'::jsonb
    );
    raise exception 'expected_quote_mismatch_not_raised';
  exception when others then
    get stacked diagnostics v_message = message_text;
    if v_message <> 'creative_generation_job_quote_mismatch' then raise; end if;
  end;

  if exists (select 1 from public.creative_job_financial_links
    where generation_job_id in (v_job_provider,v_job_kind,v_job_status,v_job_quote)) then
    raise exception 'mismatched_job_created_financial_link';
  end if;
end $$;
