-- Provider spend caps and atomic reservations. Defaults are intentionally conservative.
create table if not exists public.studio_provider_budgets (
  provider text primary key check (provider in ('deepseek','openai','anthropic','gemini')),
  daily_limit_usd numeric(12,6) not null check (daily_limit_usd > 0),
  monthly_limit_usd numeric(12,6) not null check (monthly_limit_usd > 0),
  enabled boolean not null default true,
  updated_at timestamptz not null default now(),
  updated_by uuid references auth.users(id),
  check (daily_limit_usd <= monthly_limit_usd)
);
insert into public.studio_provider_budgets(provider,daily_limit_usd,monthly_limit_usd)
values ('deepseek',5,50),('openai',5,50),('anthropic',5,50),('gemini',5,50)
on conflict (provider) do nothing;
alter table public.studio_provider_budgets enable row level security;
revoke all on public.studio_provider_budgets from public,anon,authenticated;
grant select,update on public.studio_provider_budgets to service_role;

create table if not exists public.studio_spend_reservations (
  id uuid primary key default gen_random_uuid(),
  provider text not null check (provider in ('deepseek','openai','anthropic','gemini')),
  quote_id uuid not null unique,
  owner_id uuid not null references auth.users(id) on delete cascade,
  amount_usd numeric(12,6) not null check (amount_usd > 0),
  status text not null check (status in ('reserved','settled','uncertain','released')),
  created_at timestamptz not null default now(),
  settled_at timestamptz,
  actual_cost_usd numeric(12,6) check (actual_cost_usd is null or actual_cost_usd >= 0),
  note text
);
create index if not exists studio_spend_reservations_provider_created_idx
  on public.studio_spend_reservations(provider,created_at desc);
alter table public.studio_spend_reservations enable row level security;
revoke all on public.studio_spend_reservations from public,anon,authenticated;
grant select,insert,update on public.studio_spend_reservations to service_role;

create or replace function public.reserve_studio_provider_spend(
 p_provider text,p_quote_id uuid,p_owner_id uuid,p_amount_usd numeric
) returns setof public.studio_spend_reservations
language plpgsql security invoker set search_path=''
as $$
declare v_budget public.studio_provider_budgets%rowtype; v_existing public.studio_spend_reservations%rowtype;
 v_daily numeric(12,6); v_monthly numeric(12,6);
begin
 if p_provider not in ('deepseek','openai','anthropic','gemini') or p_quote_id is null
 or p_owner_id is null or p_amount_usd is null or p_amount_usd <= 0 then
   raise exception 'invalid_spend_reservation';
 end if;
 perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_provider,1));
 select * into v_existing from public.studio_spend_reservations where quote_id=p_quote_id;
 if found then
   if v_existing.owner_id <> p_owner_id or v_existing.provider <> p_provider
      or v_existing.amount_usd <> p_amount_usd then raise exception 'spend_reservation_conflict'; end if;
   if v_existing.status = 'released' then raise exception 'spend_reservation_released'; end if;
   return next v_existing; return;
 end if;
 select * into v_budget from public.studio_provider_budgets where provider=p_provider for update;
 if not found or not v_budget.enabled then raise exception 'provider_budget_disabled'; end if;
 select coalesce(sum(case when status='settled' then coalesce(actual_cost_usd,amount_usd) else amount_usd end),0) into v_daily from public.studio_spend_reservations
  where provider=p_provider and status in ('reserved','settled','uncertain')
  and created_at >= date_trunc('day',pg_catalog.now());
 select coalesce(sum(case when status='settled' then coalesce(actual_cost_usd,amount_usd) else amount_usd end),0) into v_monthly from public.studio_spend_reservations
  where provider=p_provider and status in ('reserved','settled','uncertain')
  and created_at >= date_trunc('month',pg_catalog.now());
 if v_daily+p_amount_usd > v_budget.daily_limit_usd then raise exception 'provider_daily_budget_exceeded'; end if;
 if v_monthly+p_amount_usd > v_budget.monthly_limit_usd then raise exception 'provider_monthly_budget_exceeded'; end if;
 insert into public.studio_spend_reservations(provider,quote_id,owner_id,amount_usd,status)
 values(p_provider,p_quote_id,p_owner_id,p_amount_usd,'reserved') returning * into v_existing;
 return next v_existing;
end; $$;

create or replace function public.finish_studio_provider_spend(
 p_quote_id uuid,p_status text,p_actual_cost_usd numeric default null,p_note text default null
) returns setof public.studio_spend_reservations
language plpgsql security invoker set search_path=''
as $$
declare v_row public.studio_spend_reservations%rowtype;
begin
 if p_status not in ('settled','uncertain','released') then raise exception 'invalid_spend_status'; end if;
 if p_status='settled' and (p_actual_cost_usd is null or p_actual_cost_usd < 0) then raise exception 'actual_cost_required'; end if;
 select * into v_row from public.studio_spend_reservations where quote_id=p_quote_id for update;
 if not found then raise exception 'spend_reservation_not_found'; end if;
 if v_row.status <> 'reserved' then
   if v_row.status=p_status and v_row.actual_cost_usd is not distinct from p_actual_cost_usd then return next v_row; return; end if;
   raise exception 'spend_reservation_already_finalized';
 end if;
 update public.studio_spend_reservations set status=p_status,
   actual_cost_usd=p_actual_cost_usd, settled_at=pg_catalog.now(), note=left(p_note,300)
 where quote_id=p_quote_id returning * into v_row;
 return next v_row;
end; $$;

revoke all on function public.reserve_studio_provider_spend(text,uuid,uuid,numeric) from public,anon,authenticated;
revoke all on function public.finish_studio_provider_spend(uuid,text,numeric,text) from public,anon,authenticated;
grant execute on function public.reserve_studio_provider_spend(text,uuid,uuid,numeric) to service_role;
grant execute on function public.finish_studio_provider_spend(uuid,text,numeric,text) to service_role;

create table if not exists public.studio_provider_budget_events (
 id bigint generated always as identity primary key,
 provider text not null check (provider in ('deepseek','openai','anthropic','gemini')),
 actor_user_id uuid not null references auth.users(id),
 previous_value jsonb not null,
 new_value jsonb not null,
 created_at timestamptz not null default now()
);
alter table public.studio_provider_budget_events enable row level security;
revoke all on public.studio_provider_budget_events from public,anon,authenticated;
grant insert,select on public.studio_provider_budget_events to service_role;

create or replace function public.update_studio_provider_budget(
 p_provider text,p_daily_limit_usd numeric,p_monthly_limit_usd numeric,p_enabled boolean,p_actor_user_id uuid
) returns setof public.studio_provider_budgets
language plpgsql security invoker set search_path=''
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
