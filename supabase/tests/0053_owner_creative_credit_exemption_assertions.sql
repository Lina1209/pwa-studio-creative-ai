-- Verify owner creative jobs skip only internal credits and still reserve/settle provider spend.
do $$
declare
  v_owner uuid := '96000000-0000-0000-0000-000000000001';
  v_actor uuid := '96000000-0000-0000-0000-000000000002';
  v_job uuid := '96000000-0000-0000-0000-000000000011';
  v_job_mismatch uuid := '96000000-0000-0000-0000-000000000012';
  v_quote uuid := '96000000-0000-0000-0000-000000000021';
  v_quote_mismatch uuid := '96000000-0000-0000-0000-000000000022';
  v_key uuid := '96000000-0000-0000-0000-000000000031';
  v_original_enabled boolean;
  v_original_daily numeric;
  v_original_monthly numeric;
  v_link public.creative_job_financial_links%rowtype;
  v_spend public.studio_spend_reservations%rowtype;
  v_message text;
begin
  insert into auth.users(id) values (v_owner),(v_actor) on conflict do nothing;

  select enabled,daily_limit_usd,monthly_limit_usd
    into v_original_enabled,v_original_daily,v_original_monthly
    from public.studio_provider_budgets where provider='gemini';

  perform * from public.update_studio_provider_budget('gemini',100,1000,true,v_actor);

  insert into public.generation_jobs(
    id,owner_id,kind,provider,model,status,prompt,settings,confirmation_required,confirmed_at
  ) values (
    v_job,v_owner,'image','gemini','test-model','processing','Owner exemption test prompt',
    jsonb_build_object('quote_id',v_quote::text,'owner_credit_exempt',true),true,pg_catalog.now()
  ), (
    v_job_mismatch,v_owner,'image','gemini','test-model','processing','Owner mismatch test prompt',
    jsonb_build_object('quote_id',v_quote_mismatch::text,'owner_credit_exempt',true),true,pg_catalog.now()
  );

  select * into v_link from public.reserve_creative_job_financials(
    v_owner,v_job,v_quote,v_key,'gemini',7,'ci-owner-v1',0.067,
    'image_generation','{"owner_credit_exempt":true}'::jsonb
  );

  if not v_link.owner_credit_exempt or v_link.credit_reservation_quote_id is not null then
    raise exception 'owner_internal_credit_reservation_was_not_exempted';
  end if;
  if exists (select 1 from public.credit_reservations where quote_id=v_quote) then
    raise exception 'owner_credit_ledger_entry_must_not_be_created';
  end if;
  select * into v_spend from public.studio_spend_reservations where quote_id=v_quote;
  if not found or v_spend.status <> 'reserved' or v_spend.amount_usd <> 0.067 then
    raise exception 'owner_provider_spend_was_not_reserved';
  end if;

  select * into v_link from public.finish_creative_job_financials(
    v_quote,'settled',0.067,'owner image provider completed','estimated'
  );
  if v_link.status <> 'settled' or not v_link.owner_credit_exempt then
    raise exception 'owner_creative_job_not_settled';
  end if;
  if exists (select 1 from public.credit_reservations where quote_id=v_quote) then
    raise exception 'owner_settlement_created_internal_credit_reservation';
  end if;
  select * into v_spend from public.studio_spend_reservations where quote_id=v_quote;
  if v_spend.status <> 'settled' or v_spend.actual_cost_usd <> 0.067 then
    raise exception 'owner_provider_spend_not_settled';
  end if;

  -- The financial snapshot cannot elevate a job whose server-created snapshot differs.
  begin
    perform * from public.reserve_creative_job_financials(
      v_owner,v_job_mismatch,v_quote_mismatch,
      '96000000-0000-0000-0000-000000000033','gemini',7,'ci-owner-v1',0.067,
      'image_generation','{}'::jsonb
    );
    raise exception 'mismatched_owner_exemption_snapshot_was_accepted';
  exception when others then
    get stacked diagnostics v_message = message_text;
    if v_message <> 'creative_owner_exemption_snapshot_mismatch' then raise; end if;
  end;

  -- A malformed exemption flag must fail closed before any financial reservation.
  begin
    perform * from public.reserve_creative_job_financials(
      v_owner,v_job,'96000000-0000-0000-0000-000000000022',
      '96000000-0000-0000-0000-000000000032','gemini',7,'ci-owner-v1',0.067,
      'image_generation','{"owner_credit_exempt":"true"}'::jsonb
    );
    raise exception 'malformed_owner_exemption_flag_was_accepted';
  exception when others then
    get stacked diagnostics v_message = message_text;
    if v_message <> 'invalid_owner_credit_exemption_flag' then raise; end if;
  end;

  perform * from public.update_studio_provider_budget(
    'gemini',v_original_daily,v_original_monthly,v_original_enabled,v_actor
  );
end $$;
