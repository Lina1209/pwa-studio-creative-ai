-- Tighten creative financial reservation binding and preserve audit-only writes.
-- Apply after 0034. This migration changes database policy only; it does not call providers.

-- Administrative financial settings must be changed through their audited RPCs.
revoke update on table public.studio_financial_controls from service_role;
grant select on table public.studio_financial_controls to service_role;

revoke update on table public.studio_provider_budgets from service_role;
grant select on table public.studio_provider_budgets to service_role;

-- Audit history is append-only through the SECURITY DEFINER RPCs; the backend
-- service role must not be able to manufacture audit entries directly.
revoke insert on table public.studio_financial_control_events from service_role;
grant select on table public.studio_financial_control_events to service_role;
revoke insert on table public.studio_provider_budget_events from service_role;
grant select on table public.studio_provider_budget_events to service_role;

-- SECURITY DEFINER lets the audited functions perform their narrow writes without
-- granting the backend a second, unaudited direct UPDATE path.
create or replace function public.set_studio_financial_controls(
  p_actor_user_id uuid,
  p_paid_generation_enabled boolean default null,
  p_provider_enabled jsonb default null
)
returns setof public.studio_financial_controls
language plpgsql security definer set search_path = ''
as $$
declare
  v_old public.studio_financial_controls%rowtype;
  v_new public.studio_financial_controls%rowtype;
begin
  if p_actor_user_id is null then raise exception 'actor_required'; end if;
  if p_paid_generation_enabled is null and p_provider_enabled is null then
    raise exception 'financial_control_change_required';
  end if;
  if p_provider_enabled is not null and (
    pg_catalog.jsonb_typeof(p_provider_enabled) <> 'object'
    or exists (
      select 1 from pg_catalog.jsonb_each(p_provider_enabled) e
      where e.key not in ('deepseek','openai','anthropic','gemini')
         or pg_catalog.jsonb_typeof(e.value) <> 'boolean'
    )
  ) then raise exception 'invalid_provider_switches'; end if;

  select * into v_old from public.studio_financial_controls where id = true for update;
  if not found then raise exception 'financial_controls_not_initialized'; end if;

  update public.studio_financial_controls
     set paid_generation_enabled = coalesce(p_paid_generation_enabled, paid_generation_enabled),
         provider_enabled = case when p_provider_enabled is null then provider_enabled else provider_enabled || p_provider_enabled end,
         updated_at = pg_catalog.now(), updated_by = p_actor_user_id
   where id = true returning * into v_new;

  if p_paid_generation_enabled is not null and
     p_paid_generation_enabled is distinct from v_old.paid_generation_enabled then
    insert into public.studio_financial_control_events(actor_user_id,action,previous_value,new_value)
    values (p_actor_user_id,'global_switch_changed',
      pg_catalog.jsonb_build_object('enabled',v_old.paid_generation_enabled),
      pg_catalog.jsonb_build_object('enabled',v_new.paid_generation_enabled));
  end if;
  if p_provider_enabled is not null and (v_new.provider_enabled is distinct from v_old.provider_enabled) then
    insert into public.studio_financial_control_events(actor_user_id,action,previous_value,new_value)
    values (p_actor_user_id,'provider_switches_changed',v_old.provider_enabled,v_new.provider_enabled);
  end if;
  return next v_new;
end;
$$;
revoke all on function public.set_studio_financial_controls(uuid,boolean,jsonb) from public,anon,authenticated;
grant execute on function public.set_studio_financial_controls(uuid,boolean,jsonb) to service_role;

create or replace function public.update_studio_provider_budget(
 p_provider text,p_daily_limit_usd numeric,p_monthly_limit_usd numeric,p_enabled boolean,p_actor_user_id uuid
) returns setof public.studio_provider_budgets
language plpgsql security definer set search_path=''
as $$
declare v_old public.studio_provider_budgets%rowtype; v_new public.studio_provider_budgets%rowtype;
begin
 if p_provider not in ('deepseek','openai','anthropic','gemini') or p_actor_user_id is null
 or p_daily_limit_usd is null or p_monthly_limit_usd is null or p_enabled is null
 or p_daily_limit_usd <= 0 or p_monthly_limit_usd < p_daily_limit_usd
 then raise exception 'invalid_provider_budget'; end if;
 select * into v_old from public.studio_provider_budgets where provider=p_provider for update;
 if not found then raise exception 'provider_budget_not_found'; end if;
 update public.studio_provider_budgets set daily_limit_usd=p_daily_limit_usd,
 monthly_limit_usd=p_monthly_limit_usd,enabled=p_enabled,updated_at=pg_catalog.now(),
 updated_by=p_actor_user_id where provider=p_provider returning * into v_new;
 insert into public.studio_provider_budget_events(provider,actor_user_id,previous_value,new_value)
 values(p_provider,p_actor_user_id,
  pg_catalog.jsonb_build_object('daily_limit_usd',v_old.daily_limit_usd,'monthly_limit_usd',v_old.monthly_limit_usd,'enabled',v_old.enabled),
  pg_catalog.jsonb_build_object('daily_limit_usd',v_new.daily_limit_usd,'monthly_limit_usd',v_new.monthly_limit_usd,'enabled',v_new.enabled));
 return next v_new;
end; $$;
revoke all on function public.update_studio_provider_budget(text,numeric,numeric,boolean,uuid) from public,anon,authenticated;
grant execute on function public.update_studio_provider_budget(text,numeric,numeric,boolean,uuid) to service_role;

-- Recreate the reservation RPC with server-side checks against the locked job row.
-- Exact idempotent retries are returned before lifecycle checks, so retries remain safe
-- after a successfully completed job.
create or replace function public.reserve_creative_job_financials(
  p_owner_id uuid,
  p_generation_job_id uuid,
  p_quote_id uuid,
  p_idempotency_key uuid,
  p_provider text,
  p_estimated_credits bigint,
  p_price_version text,
  p_estimated_cost_usd numeric,
  p_operation_type text,
  p_operation_snapshot jsonb default '{}'::jsonb
) returns setof public.creative_job_financial_links
language plpgsql security definer set search_path='' as $creative_financial$
declare
  v_job public.generation_jobs%rowtype;
  v_existing public.creative_job_financial_links%rowtype;
  v_link public.creative_job_financial_links%rowtype;
  v_expected_kind text;
begin
  if p_owner_id is null or p_generation_job_id is null or p_quote_id is null
     or p_idempotency_key is null or p_provider is null or p_provider not in ('deepseek','openai','anthropic','gemini')
     or p_estimated_credits is null or p_estimated_credits <= 0
     or p_price_version is null or length(p_price_version)=0
     or p_estimated_cost_usd is null or p_estimated_cost_usd <= 0
     or p_operation_type is null or length(p_operation_type)=0
     or p_operation_snapshot is null then
    raise exception 'invalid_creative_financial_reservation';
  end if;

  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended('creative-quote:' || p_quote_id::text, 42)
  );
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended('creative-idempotency:' || p_idempotency_key::text, 43)
  );

  select * into v_existing from public.creative_job_financial_links
   where quote_id=p_quote_id;
  if not found then
    select * into v_existing from public.creative_job_financial_links
     where idempotency_key=p_idempotency_key;
  end if;
  if found then
    if v_existing.owner_id <> p_owner_id
       or v_existing.generation_job_id <> p_generation_job_id
       or v_existing.quote_id <> p_quote_id
       or v_existing.idempotency_key <> p_idempotency_key
       or v_existing.provider <> p_provider
       or v_existing.estimated_credits <> p_estimated_credits
       or v_existing.estimated_cost_usd <> p_estimated_cost_usd
       or v_existing.price_version <> p_price_version
       or v_existing.operation_type <> p_operation_type
       or v_existing.operation_snapshot <> p_operation_snapshot then
      raise exception 'creative_financial_idempotency_conflict';
    end if;
    if v_existing.status='released' then
      raise exception 'creative_financial_reservation_released';
    end if;
    return next v_existing; return;
  end if;

  select * into v_job from public.generation_jobs
   where id=p_generation_job_id and owner_id=p_owner_id for update;
  if not found then raise exception 'creative_generation_job_not_found'; end if;

  v_expected_kind := case p_operation_type
    when 'image_generation' then 'image'
    when 'video_generation' then 'video'
    when 'speech_generation' then 'speech'
    when 'music_generation' then 'music'
    when 'sound_effect_generation' then 'sound_effect'
    when 'render' then 'render'
    else null
  end;
  if v_expected_kind is null or v_job.kind <> v_expected_kind then
    raise exception 'creative_generation_job_kind_mismatch';
  end if;
  if v_job.provider is distinct from p_provider then
    raise exception 'creative_generation_job_provider_mismatch';
  end if;
  if v_job.status <> 'processing' or v_job.confirmed_at is null then
    raise exception 'creative_generation_job_not_confirmed_processing';
  end if;
  if v_job.settings ->> 'quote_id' is distinct from p_quote_id::text then
    raise exception 'creative_generation_job_quote_mismatch';
  end if;

  perform public.reserve_studio_credits(
    p_owner_id,p_quote_id,p_idempotency_key,p_estimated_credits,
    p_price_version,p_operation_type,p_operation_snapshot
  );
  perform public.reserve_studio_provider_spend(
    p_provider,p_quote_id,p_owner_id,p_estimated_cost_usd
  );

  insert into public.creative_job_financial_links(
    owner_id,generation_job_id,quote_id,idempotency_key,provider,
    estimated_credits,estimated_cost_usd,price_version,operation_type,operation_snapshot,status
  ) values (
    p_owner_id,p_generation_job_id,p_quote_id,p_idempotency_key,p_provider,
    p_estimated_credits,p_estimated_cost_usd,p_price_version,p_operation_type,p_operation_snapshot,'reserved'
  ) returning * into v_link;
  return next v_link;
end; $creative_financial$;

revoke all on function public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)
  from public,anon,authenticated;
grant execute on function public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)
  to service_role;
