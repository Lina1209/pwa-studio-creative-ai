-- Fail closed by default when the financial wallet is introduced or restored.
-- Forward-only: do not rewrite already-published migrations 0028/0029.
alter table public.studio_financial_controls
  alter column paid_generation_enabled set default false,
  alter column provider_enabled set default '{"deepseek":false,"openai":false,"anthropic":false,"gemini":false}'::jsonb;

update public.studio_financial_controls
   set paid_generation_enabled = false,
       provider_enabled = coalesce(provider_enabled, '{}'::jsonb) ||
         '{"deepseek":false,"openai":false,"anthropic":false,"gemini":false}'::jsonb,
       updated_at = pg_catalog.now()
 where id = true;

alter table public.studio_provider_budgets
  alter column enabled set default false;

update public.studio_provider_budgets
   set enabled = false,
       updated_at = pg_catalog.now()
 where provider in ('deepseek','openai','anthropic','gemini');
