-- Owner-only exemption from internal creative credits.
-- Provider spend reservation and settlement remain mandatory for every operation.
-- The exemption flag is set only by the authenticated backend after canonical UUID matching.

alter table public.creative_job_financial_links
  add column if not exists owner_credit_exempt boolean not null default false,
  add column if not exists credit_reservation_quote_id uuid;

-- Preserve existing credit-ledger links while allowing owner operations to have
-- no internal credit reservation at all.
update public.creative_job_financial_links
   set credit_reservation_quote_id = quote_id
 where not owner_credit_exempt and credit_reservation_quote_id is null;

alter table public.creative_job_financial_links
  drop constraint if exists creative_job_financial_links_quote_id_fkey;

do $migration$
begin
  if not exists (
    select 1 from pg_constraint
     where conrelid='public.creative_job_financial_links'::regclass
       and conname='creative_job_financial_links_credit_reservation_quote_id_fkey'
  ) then
    alter table public.creative_job_financial_links
      add constraint creative_job_financial_links_credit_reservation_quote_id_fkey
      foreign key (credit_reservation_quote_id)
      references public.credit_reservations(quote_id) on delete restrict;
  end if;
end;
$migration$;

create unique index if not exists creative_job_financial_links_credit_reservation_quote_uidx
  on public.creative_job_financial_links(credit_reservation_quote_id)
  where credit_reservation_quote_id is not null;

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
  v_owner_credit_exempt boolean := false;
begin
  if p_owner_id is null or p_generation_job_id is null or p_quote_id is null
     or p_idempotency_key is null or p_provider is null
     or p_provider not in ('deepseek','openai','anthropic','gemini','kling','google_speech')
     or p_estimated_credits is null or p_estimated_credits <= 0
     or p_price_version is null or length(p_price_version)=0
     or p_estimated_cost_usd is null or p_estimated_cost_usd <= 0
     or p_operation_type is null or length(p_operation_type)=0
     or p_operation_snapshot is null then
    raise exception 'invalid_creative_financial_reservation';
  end if;

  if p_operation_snapshot ? 'owner_credit_exempt'
     and pg_catalog.jsonb_typeof(p_operation_snapshot->'owner_credit_exempt') <> 'boolean' then
    raise exception 'invalid_owner_credit_exemption_flag';
  end if;
  v_owner_credit_exempt := coalesce((p_operation_snapshot->>'owner_credit_exempt')::boolean,false);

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
       or v_existing.operation_snapshot <> p_operation_snapshot
       or v_existing.owner_credit_exempt <> v_owner_credit_exempt then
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
  if v_job.settings ? 'owner_credit_exempt'
     and pg_catalog.jsonb_typeof(v_job.settings->'owner_credit_exempt') <> 'boolean' then
    raise exception 'invalid_generation_job_owner_exemption_flag';
  end if;
  if coalesce((v_job.settings->>'owner_credit_exempt')::boolean,false)
       is distinct from v_owner_credit_exempt then
    raise exception 'creative_owner_exemption_snapshot_mismatch';
  end if;

  -- Only the server-verified owner path sets this flag. Every other caller
  -- still acquires the ordinary internal credit reservation.
  if not v_owner_credit_exempt then
    perform public.reserve_studio_credits(
      p_owner_id,p_quote_id,p_idempotency_key,p_estimated_credits,
      p_price_version,p_operation_type,p_operation_snapshot
    );
  end if;

  -- Never exempt provider spend: budgets and the provider's actual tariff apply
  -- to the owner exactly as they do to every other account.
  perform public.reserve_studio_provider_spend(
    p_provider,p_quote_id,p_owner_id,p_estimated_cost_usd
  );

  insert into public.creative_job_financial_links(
    owner_id,generation_job_id,quote_id,credit_reservation_quote_id,
    idempotency_key,provider,estimated_credits,estimated_cost_usd,
    price_version,operation_type,operation_snapshot,owner_credit_exempt,status
  ) values (
    p_owner_id,p_generation_job_id,p_quote_id,
    case when v_owner_credit_exempt then null else p_quote_id end,
    p_idempotency_key,p_provider,p_estimated_credits,p_estimated_cost_usd,
    p_price_version,p_operation_type,p_operation_snapshot,v_owner_credit_exempt,'reserved'
  ) returning * into v_link;
  return next v_link;
end; $creative_financial$;

create or replace function public.finish_creative_job_financials(
  p_quote_id uuid,
  p_status text,
  p_actual_cost_usd numeric default null,
  p_note text default null,
  p_cost_basis text default 'actual'
) returns setof public.creative_job_financial_links
language plpgsql security definer set search_path='' as $creative_financial$
declare
  v_link public.creative_job_financial_links%rowtype;
begin
  if p_quote_id is null or p_status is null or p_status not in ('uncertain','settled','released')
     or (p_status='settled' and (p_actual_cost_usd is null or p_actual_cost_usd < 0
                                 or p_cost_basis is null or p_cost_basis not in ('actual','estimated')))
     or (p_status <> 'settled' and (p_actual_cost_usd is not null or p_cost_basis <> 'actual')) then
    raise exception 'invalid_creative_financial_finalization';
  end if;

  select * into v_link from public.creative_job_financial_links
   where quote_id=p_quote_id for update;
  if not found then raise exception 'creative_financial_reservation_not_found'; end if;

  if v_link.status in ('settled','released') then
    if v_link.status=p_status
       and v_link.actual_cost_usd is not distinct from p_actual_cost_usd
       and v_link.cost_basis = p_cost_basis then
      return next v_link; return;
    end if;
    raise exception 'creative_financial_reservation_already_finalized';
  end if;

  if p_status='uncertain' then
    -- Keep ordinary customer credits reserved, when such a reservation exists.
    -- Provider spend remains uncertain and is reconciled independently.
    perform public.finish_studio_provider_spend(
      p_quote_id,'uncertain',null,p_note
    );
    update public.creative_job_financial_links
       set status='uncertain', note=left(p_note,300), updated_at=pg_catalog.now()
     where quote_id=p_quote_id returning * into v_link;
    return next v_link; return;
  end if;

  if not v_link.owner_credit_exempt then
    if p_status='settled' then
      perform public.finish_studio_credit_reservation(
        p_quote_id,'settled','creative_provider_completed'
      );
    else
      perform public.finish_studio_credit_reservation(
        p_quote_id,'released','creative_provider_definitively_rejected'
      );
    end if;
  end if;

  if p_status='settled' then
    perform public.finish_studio_provider_spend(
      p_quote_id,'settled',p_actual_cost_usd,p_note
    );
  else
    perform public.finish_studio_provider_spend(
      p_quote_id,'released',null,p_note
    );
  end if;

  update public.creative_job_financial_links
     set status=p_status, actual_cost_usd=p_actual_cost_usd, cost_basis=p_cost_basis,
         note=left(p_note,300), updated_at=pg_catalog.now(),
         finalized_at=pg_catalog.now()
   where quote_id=p_quote_id returning * into v_link;
  return next v_link;
end; $creative_financial$;

revoke all on function public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)
  from public,anon,authenticated;
revoke all on function public.finish_creative_job_financials(uuid,text,numeric,text,text)
  from public,anon,authenticated;
grant execute on function public.reserve_creative_job_financials(uuid,uuid,uuid,uuid,text,bigint,text,numeric,text,jsonb)
  to service_role;
grant execute on function public.finish_creative_job_financials(uuid,text,numeric,text,text)
  to service_role;
