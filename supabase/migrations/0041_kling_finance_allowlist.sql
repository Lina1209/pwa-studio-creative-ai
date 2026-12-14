-- Extend the financial allowlist for Kling without enabling paid generation.
-- This migration belongs after the complete wallet/finance chain. It does not
-- activate Kling: the provider switch and budget remain explicitly disabled.

alter table public.studio_provider_budgets
  drop constraint if exists studio_provider_budgets_provider_check;
alter table public.studio_provider_budgets
  add constraint studio_provider_budgets_provider_check
  check (provider in ('deepseek','openai','anthropic','gemini','kling'));

alter table public.studio_spend_reservations
  drop constraint if exists studio_spend_reservations_provider_check;
alter table public.studio_spend_reservations
  add constraint studio_spend_reservations_provider_check
  check (provider in ('deepseek','openai','anthropic','gemini','kling'));

alter table public.creative_job_financial_links
  drop constraint if exists creative_job_financial_links_provider_check;
alter table public.creative_job_financial_links
  add constraint creative_job_financial_links_provider_check
  check (provider in ('deepseek','openai','anthropic','gemini','kling'));

alter table public.studio_provider_budget_events
  drop constraint if exists studio_provider_budget_events_provider_check;
alter table public.studio_provider_budget_events
  add constraint studio_provider_budget_events_provider_check
  check (provider in ('deepseek','openai','anthropic','gemini','kling'));

-- Add the new switch as false and preserve all existing provider settings.
alter table public.studio_financial_controls
  alter column provider_enabled set default
  '{"deepseek":false,"openai":false,"anthropic":false,"gemini":false,"kling":false}'::jsonb;

update public.studio_financial_controls
   set provider_enabled = coalesce(provider_enabled, '{}'::jsonb) || '{"kling":false}'::jsonb,
       updated_at = pg_catalog.now()
 where id = true;

-- A tiny placeholder cap exists only so the owner can later edit it in the
-- finance office. enabled=false prevents any reservation until explicit setup.
insert into public.studio_provider_budgets(
  provider, daily_limit_usd, monthly_limit_usd, enabled
) values ('kling', 0.000001, 0.000001, false)
on conflict (provider) do update set enabled = false, updated_at = pg_catalog.now();

-- Extend the provider allowlists inside the existing security-definer/invoker
-- RPCs without changing their locking, idempotency, audit or settlement logic.
do $migration$
declare
  v_definition text;
  v_old constant text := $old$'deepseek','openai','anthropic','gemini'$old$;
  v_new constant text := $new$'deepseek','openai','anthropic','gemini','kling'$new$;
  v_functions regprocedure[] := array[
    'public.set_studio_financial_controls(uuid,boolean,jsonb)'::regprocedure,
    'public.reserve_studio_provider_spend(text,uuid,uuid,numeric)'::regprocedure,
    'public.update_studio_provider_budget(text,numeric,numeric,boolean,uuid)'::regprocedure,
    'public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)'::regprocedure
  ];
  v_function regprocedure;
begin
  foreach v_function in array v_functions loop
    v_definition := pg_catalog.pg_get_functiondef(v_function);
    if pg_catalog.strpos(v_definition, v_old) = 0 then
      raise exception 'kling_provider_allowlist_source_not_found: %', v_function;
    end if;
    v_definition := pg_catalog.replace(v_definition, v_old, v_new);
    execute v_definition;
  end loop;
end;
$migration$;
