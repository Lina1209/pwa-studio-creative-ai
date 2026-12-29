-- Keep provider spend reservations server-only while allowing the audited RPC
-- to lock the budget row after 0035 revoked direct UPDATE from service_role.
-- SECURITY DEFINER is restricted to service_role execution and uses an empty search_path.

create or replace function public.reserve_studio_provider_spend(
 p_provider text,p_quote_id uuid,p_owner_id uuid,p_amount_usd numeric
) returns setof public.studio_spend_reservations
language plpgsql
security definer
set search_path=''
as $function$
declare
 v_budget public.studio_provider_budgets%rowtype;
 v_existing public.studio_spend_reservations%rowtype;
 v_daily numeric(12,6);
 v_monthly numeric(12,6);
begin
 if p_provider not in ('deepseek','openai','anthropic','gemini','kling')
    or p_quote_id is null or p_owner_id is null
    or p_amount_usd is null or p_amount_usd <= 0 then
   raise exception 'invalid_spend_reservation';
 end if;

 perform pg_catalog.pg_advisory_xact_lock(
   pg_catalog.hashtextextended(p_provider,1)
 );

 select * into v_existing
 from public.studio_spend_reservations
 where quote_id=p_quote_id;

 if found then
   if v_existing.owner_id <> p_owner_id
      or v_existing.provider <> p_provider
      or v_existing.amount_usd <> p_amount_usd then
     raise exception 'spend_reservation_conflict';
   end if;
   if v_existing.status='released' then
     raise exception 'spend_reservation_released';
   end if;
   return next v_existing;
   return;
 end if;

 select * into v_budget
 from public.studio_provider_budgets
 where provider=p_provider
 for update;

 if not found or not v_budget.enabled then
   raise exception 'provider_budget_disabled';
 end if;

 select coalesce(sum(
   case when status='settled'
     then coalesce(actual_cost_usd,amount_usd)
     else amount_usd end
 ),0)
 into v_daily
 from public.studio_spend_reservations
 where provider=p_provider
   and status in ('reserved','settled','uncertain')
   and created_at >= date_trunc('day',pg_catalog.now());

 select coalesce(sum(
   case when status='settled'
     then coalesce(actual_cost_usd,amount_usd)
     else amount_usd end
 ),0)
 into v_monthly
 from public.studio_spend_reservations
 where provider=p_provider
   and status in ('reserved','settled','uncertain')
   and created_at >= date_trunc('month',pg_catalog.now());

 if v_daily+p_amount_usd > v_budget.daily_limit_usd then
   raise exception 'provider_daily_budget_exceeded';
 end if;
 if v_monthly+p_amount_usd > v_budget.monthly_limit_usd then
   raise exception 'provider_monthly_budget_exceeded';
 end if;

 insert into public.studio_spend_reservations(
   provider,quote_id,owner_id,amount_usd,status
 ) values (
   p_provider,p_quote_id,p_owner_id,p_amount_usd,'reserved'
 ) returning * into v_existing;

 return next v_existing;
end;
$function$;

revoke all on function public.reserve_studio_provider_spend(text,uuid,uuid,numeric)
 from public,anon,authenticated;
grant execute on function public.reserve_studio_provider_spend(text,uuid,uuid,numeric)
 to service_role;
