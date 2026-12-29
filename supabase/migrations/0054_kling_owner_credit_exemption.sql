-- Carry the canonical backend owner exemption into Kling's durable generation job.
-- Provider spend reservation remains atomic and mandatory for every account.
-- Kling remains disabled unless its existing server and financial switches are enabled.

create or replace function public.admit_kling_video_generation_job(
  p_owner_id uuid,
  p_video_job_id uuid,
  p_quote_id uuid,
  p_idempotency_key uuid,
  p_estimated_credits bigint,
  p_price_version text,
  p_estimated_cost_usd numeric,
  p_operation_snapshot jsonb
) returns table(outcome text, job_id uuid, financial_link_id uuid)
language plpgsql security definer set search_path='' as $admit$
declare
  v_video public.video_generation_jobs%rowtype;
  v_controls public.studio_financial_controls%rowtype;
  v_financial public.creative_job_financial_links%rowtype;
  v_prompt text;
  v_settings jsonb;
  v_owner_credit_exempt boolean := false;
begin
  if p_owner_id is null or p_video_job_id is null or p_quote_id is null
     or p_idempotency_key is null or p_estimated_credits is null or p_estimated_credits <= 0
     or p_price_version is null or length(pg_catalog.btrim(p_price_version)) = 0
     or p_estimated_cost_usd is null or p_estimated_cost_usd <= 0
     or p_operation_snapshot is null
     or pg_catalog.jsonb_typeof(p_operation_snapshot) <> 'object'
     or pg_catalog.octet_length(p_operation_snapshot::text) > 16384 then
    raise exception 'invalid_kling_video_admission';
  end if;

  if p_operation_snapshot ? 'owner_credit_exempt'
     and pg_catalog.jsonb_typeof(p_operation_snapshot->'owner_credit_exempt') <> 'boolean' then
    raise exception 'invalid_kling_owner_exemption_flag';
  end if;
  v_owner_credit_exempt := coalesce((p_operation_snapshot->>'owner_credit_exempt')::boolean,false);

  select * into v_video from public.video_generation_jobs
   where id=p_video_job_id and owner_id=p_owner_id for update;
  if not found then raise exception 'video_generation_job_not_found'; end if;

  -- Exact retries are allowed only when the durable queue and both ledgers
  -- already agree. A queued row without a financial link is never trusted.
  if v_video.status='queued' then
    select * into v_financial from public.creative_job_financial_links
     where generation_job_id=p_video_job_id;
    if not found or v_financial.owner_id <> p_owner_id
       or v_financial.quote_id <> p_quote_id
       or v_financial.idempotency_key <> p_idempotency_key
       or v_financial.provider <> 'kling'
       or v_financial.estimated_credits <> p_estimated_credits
       or v_financial.estimated_cost_usd <> p_estimated_cost_usd
       or v_financial.price_version <> p_price_version
       or v_financial.owner_credit_exempt is distinct from v_owner_credit_exempt
       or v_financial.status <> 'reserved' then
      raise exception 'kling_video_admission_replay_conflict';
    end if;
    return query select 'already_admitted'::text,p_video_job_id,v_financial.id;
    return;
  end if;
  if v_video.status <> 'prepared' then
    raise exception 'video_generation_job_not_prepared';
  end if;

  select * into v_controls from public.studio_financial_controls
   where id=true for share;
  if not found or v_controls.paid_generation_enabled is distinct from true
     or v_controls.provider_enabled->>'kling' is distinct from 'true' then
    raise exception 'kling_financial_controls_disabled';
  end if;

  v_prompt := v_video.request_snapshot #>> '{brief,prompt}';
  if v_prompt is null or pg_catalog.length(pg_catalog.btrim(v_prompt)) < 1
     or pg_catalog.length(v_prompt) > 12000
     or pg_catalog.jsonb_typeof(v_video.request_snapshot->'brief') <> 'object' then
    raise exception 'invalid_kling_video_snapshot';
  end if;

  v_settings := coalesce(v_video.request_snapshot->'brief','{}'::jsonb)
    || pg_catalog.jsonb_build_object(
      'quote_id',p_quote_id::text,
      'provider','kling',
      'model','kling-4.0-omni',
      'cost_basis','estimated',
      'owner_credit_exempt',v_owner_credit_exempt
    );

  -- The financial binding requires a processing, confirmed generation_jobs
  -- row with matching provider, kind, quote_id and operation_type.
  insert into public.generation_jobs(
    id,owner_id,kind,provider,model,status,prompt,settings,
    estimated_cost_usd,currency,confirmation_required,confirmed_at
  ) values (
    p_video_job_id,p_owner_id,'video','kling','kling-4.0-omni','processing',
    v_prompt,v_settings,p_estimated_cost_usd,'USD',true,pg_catalog.now()
  );

  select * into v_financial from public.reserve_creative_job_financials(
    p_owner_id,p_video_job_id,p_quote_id,p_idempotency_key,'kling',
    p_estimated_credits,p_price_version,p_estimated_cost_usd,
    'video_generation',p_operation_snapshot
  );
  if not found then raise exception 'kling_video_financial_reservation_missing'; end if;

  update public.video_generation_jobs
     set status='queued',provider='kling',updated_at=pg_catalog.now()
   where id=p_video_job_id and owner_id=p_owner_id and status='prepared';
  if not found then raise exception 'kling_video_queue_transition_conflict'; end if;

  insert into public.video_generation_job_events(
    job_id,owner_id,event_type,from_status,to_status,event_data
  ) values (
    p_video_job_id,p_owner_id,'job.admitted','prepared','queued',
    pg_catalog.jsonb_build_object(
      'provider','kling','quote_id',p_quote_id,
      'financial_link_id',v_financial.id,'cost_basis','estimated',
      'owner_credit_exempt',v_owner_credit_exempt
    )
  );

  return query select 'admitted'::text,p_video_job_id,v_financial.id;
end;
$admit$;

revoke all on function public.admit_kling_video_generation_job(uuid,uuid,uuid,uuid,bigint,text,numeric,jsonb)
  from public,anon,authenticated;
grant execute on function public.admit_kling_video_generation_job(uuid,uuid,uuid,uuid,bigint,text,numeric,jsonb)
  to service_role;
