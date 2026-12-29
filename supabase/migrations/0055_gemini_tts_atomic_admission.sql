-- Gemini TTS quote + durable job + combined internal-credit/provider-spend admission.
-- This migration creates no provider enablement and performs no provider calls.

create table if not exists public.speech_generation_quotes (
  quote_id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete cascade,
  request_fingerprint text not null check (request_fingerprint ~ '^[0-9a-f]{64}$'),
  model text not null,
  voice text not null,
  style text,
  project_id uuid,
  estimated_cost_usd numeric(12,6) not null check (estimated_cost_usd > 0),
  estimated_credits bigint not null check (estimated_credits > 0),
  price_version text not null check (length(btrim(price_version)) > 0),
  expires_at timestamptz not null,
  consumed_at timestamptz,
  generation_job_id uuid references public.generation_jobs(id) on delete restrict,
  created_at timestamptz not null default now(),
  check ((consumed_at is null and generation_job_id is null)
      or (consumed_at is not null and generation_job_id is not null))
);

create index if not exists speech_generation_quotes_owner_expiry_idx
  on public.speech_generation_quotes(owner_id, expires_at desc);

alter table public.speech_generation_quotes enable row level security;
revoke all on public.speech_generation_quotes from public, anon, authenticated;
grant select, insert, update on public.speech_generation_quotes to service_role;

create or replace function public.admit_speech_generation_job(
  p_owner_id uuid,
  p_quote_id uuid,
  p_request_fingerprint text,
  p_prompt text,
  p_voice text,
  p_style text,
  p_project_id uuid,
  p_owner_credit_exempt boolean
) returns table(outcome text, job_id uuid, financial_link_id uuid)
language plpgsql security definer set search_path='' as $admit$
declare
  v_quote public.speech_generation_quotes%rowtype;
  v_controls public.studio_financial_controls%rowtype;
  v_job_id uuid;
  v_financial public.creative_job_financial_links%rowtype;
  v_settings jsonb;
  v_snapshot jsonb;
  v_now timestamptz := pg_catalog.now();
begin
  if p_owner_id is null or p_quote_id is null
     or p_request_fingerprint is null
     or p_request_fingerprint !~ '^[0-9a-f]{64}$'
     or p_prompt is null or pg_catalog.length(pg_catalog.btrim(p_prompt)) not between 1 and 20000
     or p_voice is null or pg_catalog.length(pg_catalog.btrim(p_voice)) not between 1 and 80
     or (p_style is not null and pg_catalog.length(p_style) > 1000)
     or p_owner_credit_exempt is null then
    raise exception 'invalid_speech_generation_admission';
  end if;

  select * into v_quote
    from public.speech_generation_quotes
   where quote_id=p_quote_id and owner_id=p_owner_id
   for update;
  if not found then raise exception 'speech_quote_not_found'; end if;

  if v_quote.request_fingerprint <> p_request_fingerprint
     or v_quote.model <> 'gemini-3.8-flash-lite-tts'
     or v_quote.voice <> p_voice
     or v_quote.style is distinct from p_style
     or v_quote.project_id is distinct from p_project_id then
    raise exception 'speech_quote_fingerprint_mismatch';
  end if;

  if v_quote.consumed_at is not null then
    select * into v_financial
      from public.creative_job_financial_links
     where generation_job_id=v_quote.generation_job_id;
    if not found or v_financial.owner_id <> p_owner_id
       or v_financial.quote_id <> p_quote_id
       or v_financial.provider <> 'gemini'
       or v_financial.status not in ('reserved','uncertain','settled') then
      raise exception 'speech_admission_replay_conflict';
    end if;
    return query select 'already_admitted'::text,v_quote.generation_job_id,v_financial.id;
    return;
  end if;

  if v_quote.expires_at <= v_now then
    raise exception 'speech_quote_expired';
  end if;

  select * into v_controls
    from public.studio_financial_controls
   where id=true
   for share;
  if not found or v_controls.paid_generation_enabled is distinct from true
     or v_controls.provider_enabled->>'gemini' is distinct from 'true' then
    raise exception 'gemini_financial_controls_disabled';
  end if;

  v_job_id := pg_catalog.gen_random_uuid();
  v_settings := pg_catalog.jsonb_build_object(
    'quote_id',p_quote_id::text,
    'provider','gemini',
    'model',v_quote.model,
    'voice',v_quote.voice,
    'style',v_quote.style,
    'project_id',case when p_project_id is null then null else p_project_id::text end,
    'estimated_credits',v_quote.estimated_credits,
    'price_version',v_quote.price_version,
    'owner_credit_exempt',p_owner_credit_exempt,
    'provider_submission_state','prepared',
    'media_link_pending',false
  );
  v_snapshot := pg_catalog.jsonb_build_object(
    'provider','gemini',
    'model',v_quote.model,
    'voice',v_quote.voice,
    'estimated_cost_usd',v_quote.estimated_cost_usd,
    'credits',v_quote.estimated_credits,
    'credit_price_version',v_quote.price_version,
    'owner_credit_exempt',p_owner_credit_exempt,
    'request_fingerprint',p_request_fingerprint
  );

  insert into public.generation_jobs(
    id,owner_id,kind,provider,model,status,prompt,settings,
    estimated_cost_usd,currency,confirmation_required,confirmed_at
  ) values (
    v_job_id,p_owner_id,'speech','gemini',v_quote.model,'processing',
    pg_catalog.btrim(p_prompt),v_settings,
    v_quote.estimated_cost_usd,'USD',true,v_now
  );

  select * into v_financial from public.reserve_creative_job_financials(
    p_owner_id,v_job_id,p_quote_id,p_quote_id,'gemini',
    v_quote.estimated_credits,v_quote.price_version,
    v_quote.estimated_cost_usd,'speech_generation',v_snapshot
  );
  if not found then raise exception 'speech_financial_reservation_missing'; end if;

  update public.speech_generation_quotes
     set consumed_at=v_now,generation_job_id=v_job_id
   where quote_id=p_quote_id and owner_id=p_owner_id and consumed_at is null;
  if not found then raise exception 'speech_quote_consume_conflict'; end if;

  return query select 'admitted'::text,v_job_id,v_financial.id;
end;
$admit$;

revoke all on function public.admit_speech_generation_job(uuid,uuid,text,text,text,text,uuid,boolean)
  from public,anon,authenticated;
grant execute on function public.admit_speech_generation_job(uuid,uuid,text,text,text,text,uuid,boolean)
  to service_role;
