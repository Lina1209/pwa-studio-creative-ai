-- PWA Studio — atomic generation quote + credit reservation design
-- STATUS: DESIGN DRAFT ONLY. DO NOT APPLY TO PRODUCTION.
-- This is deliberately outside supabase/migrations/.
--
-- Preconditions:
-- - Reconcile live migration history and schema first.
-- - Test against a disposable clone with pgTAP/concurrency tests.
-- - Agree product credit denomination and refund policy.
-- - Review all SECURITY DEFINER ownership and grants.
--
-- Design principles:
-- 1 USD is the accounting reference currency; credits are a separate product unit.
-- 2 Provider estimate, provider actual, customer debit and platform margin are distinct.
-- 3 A quote is random, short-lived, immutable, single-use.
-- 4 Reserving credits and consuming a quote happen in one DB transaction.
-- 5 Client users cannot write quotes, wallet balances, ledger rows or job state.
-- 6 Retries use a client-generated operation UUID and never reserve twice.

begin;

create table if not exists public.generation_quotes (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  quote_kind text not null check (quote_kind in ('image','video','music','speech','sound_effect','render')),
  quote_snapshot jsonb not null,
  provider text not null,
  model text not null,
  estimated_provider_cost_usd numeric(18,8) not null check (estimated_provider_cost_usd >= 0),
  credits_to_reserve numeric(18,6) not null check (credits_to_reserve > 0),
  pricing_version text not null,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  consumed_at timestamptz,
  consumed_request_id uuid,
  constraint generation_quotes_expiry_after_creation check (expires_at > created_at),
  constraint generation_quotes_consumption_pair check (
    (consumed_at is null and consumed_request_id is null)
    or (consumed_at is not null and consumed_request_id is not null)
  ),
  constraint generation_quotes_request_unique unique (owner_id, consumed_request_id)
);

create index if not exists generation_quotes_owner_expiry_idx
  on public.generation_quotes(owner_id, expires_at desc);

create table if not exists public.credit_wallets (
  owner_id uuid primary key references auth.users(id) on delete cascade,
  available_credits numeric(18,6) not null default 0 check (available_credits >= 0),
  reserved_credits numeric(18,6) not null default 0 check (reserved_credits >= 0),
  updated_at timestamptz not null default now()
);

create table if not exists public.credit_ledger (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete restrict,
  generation_job_id uuid,
  event_type text not null check (event_type in (
    'top_up','reservation','reservation_release','generation_charge',
    'refund','adjustment','creator_payout'
  )),
  delta_available numeric(18,6) not null default 0,
  delta_reserved numeric(18,6) not null default 0,
  currency text not null default 'CREDIT' check (currency = 'CREDIT'),
  usd_reference_amount numeric(18,8),
  idempotency_key uuid not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now(),
  constraint credit_ledger_idempotency_unique unique(owner_id, idempotency_key, event_type)
);

create index if not exists credit_ledger_owner_created_idx
  on public.credit_ledger(owner_id, created_at desc);
create index if not exists credit_ledger_job_idx
  on public.credit_ledger(generation_job_id)
  where generation_job_id is not null;

alter table public.generation_quotes enable row level security;
alter table public.credit_wallets enable row level security;
alter table public.credit_ledger enable row level security;

-- No direct client write policies. A separate safe read projection/API can be
-- designed later. The server uses service_role and audited RPCs.
revoke all on public.generation_quotes from anon, authenticated;
revoke all on public.credit_wallets from anon, authenticated;
revoke all on public.credit_ledger from anon, authenticated;
grant all on public.generation_quotes to service_role;
grant all on public.credit_wallets to service_role;
grant all on public.credit_ledger to service_role;

-- Atomically consume a quote and reserve the user's credits.
-- The caller must create the generation job separately only after this succeeds,
-- using the returned quote snapshot and operation_id. A durable transaction
-- boundary that also creates the job should replace this function before release.
create or replace function public.reserve_generation_quote(
  p_quote_id uuid,
  p_owner_id uuid,
  p_operation_id uuid
) returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  q public.generation_quotes%rowtype;
  w public.credit_wallets%rowtype;
  existing public.credit_ledger%rowtype;
  now_at timestamptz := clock_timestamp();
begin
  if coalesce(auth.role(), '') <> 'service_role' then
    raise exception 'service role required' using errcode = '42501';
  end if;

  if p_quote_id is null or p_owner_id is null or p_operation_id is null then
    raise exception 'quote, owner and operation identifiers are required'
      using errcode = '22023';
  end if;

  -- Idempotent retry: if this operation already reserved credits, return it.
  select * into existing
    from public.credit_ledger
   where owner_id = p_owner_id
     and idempotency_key = p_operation_id
     and event_type = 'reservation';

  if found then
    -- An operation ID may only replay the exact same quote. Reusing it with a
    -- different quote must never silently return a different quote snapshot.
    if existing.metadata->>'quote_id' is distinct from p_quote_id::text then
      raise exception 'operation id already belongs to a different quote'
        using errcode = '23505';
    end if;

    select * into q from public.generation_quotes
     where id = p_quote_id and owner_id = p_owner_id;
    if not found then
      raise exception 'reserved quote record not found' using errcode = 'P0002';
    end if;

    return jsonb_build_object(
      'reserved', true,
      'idempotent_replay', true,
      'quote_id', p_quote_id,
      'operation_id', p_operation_id,
      'credits_reserved', -existing.delta_available,
      'quote_snapshot', q.quote_snapshot
    );
  end if;

  select * into q
    from public.generation_quotes
   where id = p_quote_id and owner_id = p_owner_id
   for update;

  if not found then
    raise exception 'quote not found' using errcode = 'P0002';
  end if;

  if q.consumed_at is not null then
    raise exception 'quote already consumed' using errcode = '23505';
  end if;

  if q.expires_at <= now_at then
    raise exception 'quote expired' using errcode = '22023';
  end if;

  select * into w
    from public.credit_wallets
   where owner_id = p_owner_id
   for update;

  if not found then
    raise exception 'wallet not initialized' using errcode = 'P0002';
  end if;

  if w.available_credits < q.credits_to_reserve then
    raise exception 'insufficient credits' using errcode = '23514';
  end if;

  update public.credit_wallets
     set available_credits = available_credits - q.credits_to_reserve,
         reserved_credits = reserved_credits + q.credits_to_reserve,
         updated_at = now_at
   where owner_id = p_owner_id;

  insert into public.credit_ledger (
    owner_id, event_type, delta_available, delta_reserved,
    usd_reference_amount, idempotency_key, metadata
  ) values (
    p_owner_id, 'reservation', -q.credits_to_reserve, q.credits_to_reserve,
    q.estimated_provider_cost_usd, p_operation_id,
    jsonb_build_object('quote_id', q.id, 'pricing_version', q.pricing_version)
  );

  update public.generation_quotes
     set consumed_at = now_at,
         consumed_request_id = p_operation_id
   where id = q.id;

  return jsonb_build_object(
    'reserved', true,
    'idempotent_replay', false,
    'quote_id', q.id,
    'operation_id', p_operation_id,
    'credits_reserved', q.credits_to_reserve,
    'estimated_provider_cost_usd', q.estimated_provider_cost_usd,
    'quote_snapshot', q.quote_snapshot
  );
end;
$$;

revoke all on function public.reserve_generation_quote(uuid, uuid, uuid) from public, anon, authenticated;
grant execute on function public.reserve_generation_quote(uuid, uuid, uuid) to service_role;

commit;

-- NOT YET IMPLEMENTED — mandatory before any paid generation:
-- A) Atomic job creation in the same transaction as reservation.
-- B) Settle function: move reserved credits to charge only after verified provider result;
--    preserve actual provider cost as a separate USD field/event.
-- C) Release/refund function for failed/cancelled/unknown jobs with an idempotency key.
-- D) Provider billing reconciliation and immutable USD ledger separate from user credits.
-- E) Top-up/payment webhook idempotency and chargeback/refund handling.
-- F) Exchange-rate snapshots for KZT/RUB/EUR/local display; USD remains the reference.
-- G) Concurrent tests proving exactly one reservation for duplicate requests.
-- H) Expired quote cleanup and orphan reservation reconciliation.
-- I) A safe user-facing read model for wallet balance and ledger history.
