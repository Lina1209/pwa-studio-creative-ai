DO $$
DECLARE
  v_controls public.studio_financial_controls%rowtype;
  v_paid_default text;
  v_provider_default text;
  v_budget_default text;
  v_budget_count integer;
  v_enabled_count integer;
BEGIN
  SELECT * INTO v_controls
    FROM public.studio_financial_controls
   WHERE id = true;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'finance_safe_defaults_missing_controls_row';
  END IF;

  IF v_controls.paid_generation_enabled IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'finance_safe_defaults_paid_generation_must_be_disabled';
  END IF;

  IF v_controls.provider_enabled IS DISTINCT FROM
     '{"deepseek":false,"openai":false,"anthropic":false,"gemini":false,"kling":false,"google_speech":false}'::jsonb THEN
    RAISE EXCEPTION 'finance_safe_defaults_external_providers_must_be_disabled';
  END IF;

  SELECT count(*), count(*) FILTER (WHERE enabled)
    INTO v_budget_count, v_enabled_count
    FROM public.studio_provider_budgets
   WHERE provider IN ('deepseek','openai','anthropic','gemini','kling');

  IF v_budget_count <> 5 OR v_enabled_count <> 0 THEN
    RAISE EXCEPTION 'finance_safe_defaults_all_five_provider_budgets_must_be_disabled';
  END IF;

  SELECT column_default INTO v_paid_default
    FROM information_schema.columns
   WHERE table_schema='public' AND table_name='studio_financial_controls'
     AND column_name='paid_generation_enabled';
  SELECT column_default INTO v_provider_default
    FROM information_schema.columns
   WHERE table_schema='public' AND table_name='studio_financial_controls'
     AND column_name='provider_enabled';
  SELECT column_default INTO v_budget_default
    FROM information_schema.columns
   WHERE table_schema='public' AND table_name='studio_provider_budgets'
     AND column_name='enabled';

  IF lower(coalesce(v_paid_default,'')) <> 'false' THEN
    RAISE EXCEPTION 'finance_safe_defaults_paid_generation_column_default_is_not_false: %', v_paid_default;
  END IF;
  IF position('"deepseek":false' in replace(coalesce(v_provider_default,''),' ','')) = 0
     OR position('"openai":false' in replace(coalesce(v_provider_default,''),' ','')) = 0
     OR position('"anthropic":false' in replace(coalesce(v_provider_default,''),' ','')) = 0
     OR position('"gemini":false' in replace(coalesce(v_provider_default,''),' ','')) = 0
     OR position('"kling":false' in replace(coalesce(v_provider_default,''),' ','')) = 0 THEN
    RAISE EXCEPTION 'finance_safe_defaults_provider_jsonb_column_default_is_not_all_false: %', v_provider_default;
  END IF;
  IF lower(coalesce(v_budget_default,'')) <> 'false' THEN
    RAISE EXCEPTION 'finance_safe_defaults_budget_column_default_is_not_false: %', v_budget_default;
  END IF;
END
$$;
