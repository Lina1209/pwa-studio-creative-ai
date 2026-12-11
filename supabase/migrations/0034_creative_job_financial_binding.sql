-- Durable binding between a creative generation job and both financial ledgers.
-- Apply only after migrations 0028-0033. This migration does not enable any provider.
create table if not exists public.creative_job_financial_links (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete restrict,
  generation_job_id uuid not null unique references public.generation_jobs(id) on delete restrict,
  quote_id uuid not null unique references public.credit_reservations(quote_id) on delete restrict,
  idempotency_key uuid not null unique,
  provider text not null check (provider in ('deepseek','openai','anthropic','gemini')),
  estimated_credits bigint not null check (estimated_credits > 0),
  estimated_cost_usd numeric(12,6) not null check (estimated_cost_usd > 0),
  price_version text not null,
  operation_type text not null,
  operation_snapshot jsonb not null default '{}'::jsonb,
  actual_cost_usd numeric(12,6) check (actual_cost_usd is null or actual_cost_usd >= 0),
  cost_basis text not null default 'actual' check (cost_basis in ('actual','estimated')),
  status text not null check (status in ('reserved','uncertain','settled','released')),
  note text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  finalized_at timestamptz
);
create index if not exists creative_job_financial_links_owner_created_idx
  on public.creative_job_financial_links(owner_id, created_at desc);
create index if not exists creative_job_financial_links_status_created_idx
  on public.creative_job_financial_links(status, created_at)
  where status in ('reserved','uncertain');

alter table public.creative_job_financial_links enable row level security;
revoke all on public.creative_job_financial_links from public, anon, authenticated;
grant select, insert, update on public.creative_job_financial_links to service_role;

-- All three reservations/link writes happen in one PostgreSQL transaction.
-- If either ledger rejects the reservation, PostgreSQL rolls back the other one too.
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

  -- Serialize both quote reuse and idempotency-key reuse, including requests
  -- that race with different keys for the same quote.
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended('creative-quote:' || p_quote_id::text, 42)
  );
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended('creative-idempotency:' || p_idempotency_key::text, 43)
  );

  select * into v_job from public.generation_jobs
   where id=p_generation_job_id and owner_id=p_owner_id for update;
  if not found then raise exception 'creative_generation_job_not_found'; end if;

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

-- Existing provider-spend finalization originally treated "uncertain" as
-- terminal. Permit an owner reconciliation to move an uncertain spend hold
-- to settled or released, while preserving strict replay behavior.
create or replace function public.finish_studio_provider_spend(
 p_quote_id uuid,p_status text,p_actual_cost_usd numeric default null,p_note text default null
) returns setof public.studio_spend_reservations
language plpgsql security invoker set search_path='' as $$
declare v_row public.studio_spend_reservations%rowtype;
begin
 if p_quote_id is null or p_status not in ('settled','uncertain','released') then
   raise exception 'invalid_spend_status';
 end if;
 if p_status='settled' and (p_actual_cost_usd is null or p_actual_cost_usd < 0) then
   raise exception 'actual_cost_required';
 end if;
 if p_status <> 'settled' and p_actual_cost_usd is not null then
   raise exception 'actual_cost_not_allowed';
 end if;
 select * into v_row from public.studio_spend_reservations
  where quote_id=p_quote_id for update;
 if not found then raise exception 'spend_reservation_not_found'; end if;
 if v_row.status in ('settled','released') then
   if v_row.status=p_status and v_row.actual_cost_usd is not distinct from p_actual_cost_usd then
     return next v_row; return;
   end if;
   raise exception 'spend_reservation_already_finalized';
 end if;
 if v_row.status='uncertain' and p_status='uncertain' then
   if v_row.actual_cost_usd is not distinct from p_actual_cost_usd then
     return next v_row; return;
   end if;
   raise exception 'spend_reservation_uncertain_conflict';
 end if;
 update public.studio_spend_reservations set status=p_status,
   actual_cost_usd=p_actual_cost_usd,
   settled_at=case when p_status='settled' then pg_catalog.now() else null end,
   note=left(p_note,300)
 where quote_id=p_quote_id returning * into v_row;
 return next v_row;
end; $$;

-- "uncertain" deliberately keeps both underlying reservations open. The owner
-- can later reconcile and finalize as settled or released without double charging.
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
    -- Keep customer credits reserved, but mark provider spend uncertain so
    -- reconciliation can distinguish a timeout from a normal pending hold.
    perform public.finish_studio_provider_spend(
      p_quote_id,'uncertain',null,p_note
    );
    update public.creative_job_financial_links
       set status='uncertain', note=left(p_note,300), updated_at=pg_catalog.now()
     where quote_id=p_quote_id returning * into v_link;
    return next v_link; return;
  end if;

  if p_status='settled' then
    perform public.finish_studio_credit_reservation(
      p_quote_id,'settled','creative_provider_completed'
    );
    perform public.finish_studio_provider_spend(
      p_quote_id,'settled',p_actual_cost_usd,p_note
    );
  else
    perform public.finish_studio_credit_reservation(
      p_quote_id,'released','creative_provider_definitively_rejected'
    );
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
