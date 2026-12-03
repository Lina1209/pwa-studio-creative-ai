-- PROPOSED ONLY. Depends on wallet, atomic admission, worker and encrypted payload SQL.
-- Apply only to disposable PostgreSQL 17 until migration history and owner approval.
-- Provider terminal evidence and durable output metadata must exist before this RPC.
create table if not exists public.generation_settlements (
  id uuid primary key default gen_random_uuid(),
  job_id uuid not null unique references public.customer_generation_jobs(id) on delete restrict,
  owner_id uuid not null references auth.users(id) on delete restrict,
  settlement_key text not null unique check (length(settlement_key) between 16 and 160),
  provider_job_id text not null check (length(provider_job_id) between 1 and 256),
  provider_terminal_status text not null check (provider_terminal_status in ('succeeded','failed','cancelled')),
  usage_digest text not null check (usage_digest ~ '^[0-9a-f]{64}$'),
  usage_is_estimated boolean not null check (usage_is_estimated=false),
  tariff_snapshot_digest text not null check (tariff_snapshot_digest ~ '^[0-9a-f]{64}$'),
  actual_customer_credits bigint not null check (actual_customer_credits>=0),
  provider_cost_micro_usd bigint not null check (provider_cost_micro_usd>=0),
  output_sha256 text check (output_sha256 is null or output_sha256 ~ '^[0-9a-f]{64}$'),
  media_asset_id uuid,
  result text not null check (result in ('captured','released')),
  created_at timestamptz not null default now(),
  check (
    (result='captured' and provider_terminal_status='succeeded'
      and actual_customer_credits>=0 and output_sha256 is not null and media_asset_id is not null)
    or
    (result='released' and provider_terminal_status in ('failed','cancelled')
      and actual_customer_credits=0 and output_sha256 is null and media_asset_id is null
      and provider_cost_micro_usd=0)
  )
);
alter table public.generation_settlements enable row level security;
revoke all on public.generation_settlements from public,anon,authenticated,service_role;

create or replace function public.settle_generation_job(
  p_job_id uuid,
  p_owner_id uuid,
  p_settlement_key text,
  p_provider_job_id text,
  p_provider_terminal_status text,
  p_usage_digest text,
  p_usage_is_estimated boolean,
  p_tariff_snapshot_digest text,
  p_actual_customer_credits bigint,
  p_provider_cost_micro_usd bigint,
  p_output_sha256 text default null,
  p_media_asset_id uuid default null
) returns text
language plpgsql security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare
  v_job public.customer_generation_jobs%rowtype;
  v_hold public.customer_wallet_holds%rowtype;
  v_existing public.generation_settlements%rowtype;
  v_result text;
  v_outcome text;
begin
  if p_job_id is null or p_owner_id is null
    or p_settlement_key is null or length(p_settlement_key) not between 16 and 160
    or p_provider_job_id is null or length(btrim(p_provider_job_id)) not between 1 and 256
    or p_provider_terminal_status is null or p_provider_terminal_status not in ('succeeded','failed','cancelled')
    or p_usage_digest is null or p_usage_digest !~ '^[0-9a-f]{64}$'
    or p_usage_is_estimated is distinct from false
    or p_tariff_snapshot_digest is null or p_tariff_snapshot_digest !~ '^[0-9a-f]{64}$'
    or p_actual_customer_credits is null or p_actual_customer_credits<0
    or p_provider_cost_micro_usd is null or p_provider_cost_micro_usd<0 then
    raise exception 'invalid generation settlement evidence' using errcode='22023';
  end if;
  if p_provider_terminal_status='succeeded' then
    if p_output_sha256 is null or p_output_sha256 !~ '^[0-9a-f]{64}$'
      or p_media_asset_id is null then
      raise exception 'successful settlement requires validated durable output' using errcode='22023';
    end if;
    if not exists (
      select 1 from public.media_assets
      where id=p_media_asset_id and owner_id=p_owner_id
    ) then
      raise exception 'media asset is not durably recorded for this owner' using errcode='22023';
    end if;
  elsif p_actual_customer_credits<>0 or p_provider_cost_micro_usd<>0
    or p_output_sha256 is not null or p_media_asset_id is not null then
    raise exception 'failed or cancelled settlement requires confirmed zero billable usage' using errcode='22023';
  end if;

  -- Lock order matches all wallet lifecycle RPCs: account, job, hold.
  perform 1 from public.customer_wallet_accounts where owner_id=p_owner_id for update;
  if not found then return 'wallet_account_missing'; end if;
  select * into v_job from public.customer_generation_jobs
    where id=p_job_id and owner_id=p_owner_id for update;
  if not found then return 'job_not_found'; end if;
  select * into v_hold from public.customer_wallet_holds
    where generation_job_id=p_job_id and owner_id=p_owner_id for update;
  if not found then return 'hold_not_found'; end if;

  select * into v_existing from public.generation_settlements
    where job_id=p_job_id or settlement_key=p_settlement_key
    order by created_at limit 1;
  if found then
    if v_existing.job_id=p_job_id and v_existing.owner_id=p_owner_id
      and v_existing.settlement_key=p_settlement_key
      and v_existing.provider_job_id=p_provider_job_id
      and v_existing.provider_terminal_status=p_provider_terminal_status
      and v_existing.usage_digest=p_usage_digest
      and v_existing.usage_is_estimated=p_usage_is_estimated
      and v_existing.tariff_snapshot_digest=p_tariff_snapshot_digest
      and v_existing.actual_customer_credits=p_actual_customer_credits
      and v_existing.provider_cost_micro_usd=p_provider_cost_micro_usd
      and v_existing.output_sha256 is not distinct from p_output_sha256
      and v_existing.media_asset_id is not distinct from p_media_asset_id then
      return 'already_settled';
    end if;
    return 'settlement_conflict';
  end if;

  if v_job.provider_job_id is distinct from p_provider_job_id
    or v_job.provider_status is distinct from p_provider_terminal_status
    or v_job.price_snapshot_digest is distinct from p_tariff_snapshot_digest
    or v_job.state not in ('submitted','running','collecting','reconciliation_required') then
    return 'provider_or_job_state_conflict';
  end if;
  if v_hold.state<>'held' or v_hold.outcome_status not in ('pending','unknown')
    or v_hold.price_snapshot_digest is distinct from p_tariff_snapshot_digest
    or v_hold.held_credits<p_actual_customer_credits then
    return 'hold_or_tariff_conflict';
  end if;

  if v_hold.outcome_status='unknown' then
    -- Terminal provider evidence resolves the ambiguity before the existing wallet RPC.
    update public.customer_wallet_holds set outcome_status='pending'
      where id=v_hold.id and state='held' and outcome_status='unknown';
  end if;

  if p_provider_terminal_status='succeeded' then
    v_result:=public.capture_customer_wallet_hold(v_hold.id,p_actual_customer_credits);
    if v_result not in ('captured','already_captured') then
      raise exception 'wallet capture failed closed';
    end if;
    v_outcome:='captured';
  else
    v_result:=public.release_customer_wallet_hold(v_hold.id,'provider_confirmed_failure');
    if v_result not in ('released','already_released') then
      raise exception 'wallet release failed closed';
    end if;
    v_outcome:='released';
  end if;

  insert into public.generation_settlements(
    job_id,owner_id,settlement_key,provider_job_id,provider_terminal_status,
    usage_digest,usage_is_estimated,tariff_snapshot_digest,actual_customer_credits,
    provider_cost_micro_usd,output_sha256,media_asset_id,result
  ) values (
    p_job_id,p_owner_id,p_settlement_key,p_provider_job_id,p_provider_terminal_status,
    p_usage_digest,false,p_tariff_snapshot_digest,p_actual_customer_credits,
    p_provider_cost_micro_usd,p_output_sha256,p_media_asset_id,v_outcome
  );

  update public.customer_generation_jobs
    set state=case when v_outcome='captured' then 'succeeded' else 'failed' end,
        updated_at=now()
    where id=p_job_id and owner_id=p_owner_id;
  return v_outcome;
end;
$$;

revoke all on function public.settle_generation_job(uuid,uuid,text,text,text,text,boolean,text,bigint,bigint,text,uuid)
  from public,anon,authenticated;
grant execute on function public.settle_generation_job(uuid,uuid,text,text,text,text,boolean,text,bigint,bigint,text,uuid)
  to service_role;
 or p_media_asset_id is null then
      raise exception 'successful settlement requires validated durable output' using errcode='22023';
    end if;
    if not exists (select 1 from public.media_assets where id=p_media_asset_id and owner_id=p_owner_id) then
      raise exception 'media asset is not durably recorded for this owner' using errcode='22023';
    end if;
  elsif p_actual_customer_credits<>0 or p_provider_cost_micro_usd<>0
    or p_output_sha256 is not null or p_media_asset_id is not null then
    raise exception 'failed or cancelled settlement requires confirmed zero billable usage' using errcode='22023';
  end if;

  -- Lock order matches all wallet lifecycle RPCs: account, job, hold.
  perform 1 from public.customer_wallet_accounts where owner_id=p_owner_id for update;
  if not found then return 'wallet_account_missing'; end if;
  select * into v_job from public.customer_generation_jobs
    where id=p_job_id and owner_id=p_owner_id for update;
  if not found then return 'job_not_found'; end if;
  select * into v_hold from public.customer_wallet_holds
    where generation_job_id=p_job_id and owner_id=p_owner_id for update;
  if not found then return 'hold_not_found'; end if;

  select * into v_existing from public.generation_settlements
    where job_id=p_job_id or settlement_key=p_settlement_key
    order by created_at limit 1;
  if found then
    if v_existing.job_id=p_job_id and v_existing.owner_id=p_owner_id
      and v_existing.settlement_key=p_settlement_key
      and v_existing.provider_job_id=p_provider_job_id
      and v_existing.provider_terminal_status=p_provider_terminal_status
      and v_existing.usage_digest=p_usage_digest
      and v_existing.usage_is_estimated=p_usage_is_estimated
      and v_existing.tariff_snapshot_digest=p_tariff_snapshot_digest
      and v_existing.actual_customer_credits=p_actual_customer_credits
      and v_existing.provider_cost_micro_usd=p_provider_cost_micro_usd
      and v_existing.output_sha256 is not distinct from p_output_sha256
      and v_existing.media_asset_id is not distinct from p_media_asset_id then
      return 'already_settled';
    end if;
    return 'settlement_conflict';
  end if;

  if v_job.provider_job_id is distinct from p_provider_job_id
    or v_job.provider_status is distinct from p_provider_terminal_status
    or v_job.price_snapshot_digest is distinct from p_tariff_snapshot_digest
    or v_job.state not in ('submitted','running','collecting','reconciliation_required') then
    return 'provider_or_job_state_conflict';
  end if;
  if v_hold.state<>'held' or v_hold.outcome_status not in ('pending','unknown')
    or v_hold.price_snapshot_digest is distinct from p_tariff_snapshot_digest
    or v_hold.held_credits<p_actual_customer_credits then
    return 'hold_or_tariff_conflict';
  end if;

  if v_hold.outcome_status='unknown' then
    -- Terminal provider evidence resolves the ambiguity before the existing wallet RPC.
    update public.customer_wallet_holds set outcome_status='pending'
      where id=v_hold.id and state='held' and outcome_status='unknown';
  end if;

  if p_provider_terminal_status='succeeded' then
    v_result:=public.capture_customer_wallet_hold(v_hold.id,p_actual_customer_credits);
    if v_result not in ('captured','already_captured') then
      raise exception 'wallet capture failed closed';
    end if;
    v_outcome:='captured';
  else
    v_result:=public.release_customer_wallet_hold(v_hold.id,'provider_confirmed_failure');
    if v_result not in ('released','already_released') then
      raise exception 'wallet release failed closed';
    end if;
    v_outcome:='released';
  end if;

  insert into public.generation_settlements(
    job_id,owner_id,settlement_key,provider_job_id,provider_terminal_status,
    usage_digest,usage_is_estimated,tariff_snapshot_digest,actual_customer_credits,
    provider_cost_micro_usd,output_sha256,media_asset_id,result
  ) values (
    p_job_id,p_owner_id,p_settlement_key,p_provider_job_id,p_provider_terminal_status,
    p_usage_digest,false,p_tariff_snapshot_digest,p_actual_customer_credits,
    p_provider_cost_micro_usd,p_output_sha256,p_media_asset_id,v_outcome
  );

  update public.customer_generation_jobs
    set state=case when v_outcome='captured' then 'succeeded' else 'failed' end,
        updated_at=now()
    where id=p_job_id and owner_id=p_owner_id;
  return v_outcome;
end;
$$;

revoke all on function public.settle_generation_job(uuid,uuid,text,text,text,text,boolean,text,bigint,bigint,text,uuid)
  from public,anon,authenticated;
grant execute on function public.settle_generation_job(uuid,uuid,text,text,text,text,boolean,text,bigint,bigint,text,uuid)
  to service_role;
