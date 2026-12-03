-- PROPOSED ONLY. Depends on supabase/proposed/20261203_ai_admission_reservations.sql.
-- Do not apply to Supabase until migration baseline, pricing policy, and rollback are approved.
-- All balances are integer microcredits: 1 studio credit = 1,000,000 microcredits.

create table if not exists public.studio_credit_wallets (
    user_id uuid primary key references auth.users(id) on delete restrict,
    available_microcredits bigint not null default 0 check (available_microcredits >= 0),
    held_microcredits bigint not null default 0 check (held_microcredits >= 0),
    spent_microcredits bigint not null default 0 check (spent_microcredits >= 0),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

-- A price snapshot is immutable once published. Rates are microcredits per
-- million tokens; no provider USD rate or customer tariff is guessed here.
create table if not exists public.studio_credit_price_snapshots (
    id uuid primary key default gen_random_uuid(),
    provider text not null check (length(provider) between 1 and 64),
    model text not null check (length(model) between 1 and 160),
    operation text not null check (length(operation) between 1 and 96),
    version text not null check (length(version) between 1 and 96),
    input_microcredits_per_million bigint not null check (input_microcredits_per_million >= 0),
    cached_input_microcredits_per_million bigint check (cached_input_microcredits_per_million is null or cached_input_microcredits_per_million >= 0),
    output_microcredits_per_million bigint not null check (output_microcredits_per_million >= 0),
    created_at timestamptz not null default now(),
    unique(provider, model, operation, version)
);

create table if not exists public.studio_credit_holds (
    reservation_id uuid primary key references public.ai_admission_reservations(id) on delete restrict,
    user_id uuid not null references public.studio_credit_wallets(user_id) on delete restrict,
    price_snapshot_id uuid not null references public.studio_credit_price_snapshots(id) on delete restrict,
    held_microcredits bigint not null check (held_microcredits > 0),
    charged_microcredits bigint not null default 0 check (charged_microcredits >= 0),
    status text not null check (status in ('held', 'settled', 'released', 'unknown_outcome')),
    created_at timestamptz not null default now(),
    finished_at timestamptz,
    check (charged_microcredits <= held_microcredits)
);

create table if not exists public.studio_credit_ledger (
    id bigint generated always as identity primary key,
    user_id uuid not null references public.studio_credit_wallets(user_id) on delete restrict,
    reservation_id uuid not null references public.ai_admission_reservations(id) on delete restrict,
    event_type text not null check (event_type in ('hold', 'settle', 'release')),
    available_delta bigint not null,
    held_delta bigint not null,
    spent_delta bigint not null,
    created_at timestamptz not null default now(),
    unique(reservation_id, event_type),
    check (available_delta + held_delta + spent_delta = 0)
);

alter table public.studio_credit_wallets enable row level security;
alter table public.studio_credit_price_snapshots enable row level security;
alter table public.studio_credit_holds enable row level security;
alter table public.studio_credit_ledger enable row level security;
revoke all on table public.studio_credit_wallets, public.studio_credit_price_snapshots,
    public.studio_credit_holds, public.studio_credit_ledger
    from public, anon, authenticated, service_role;


-- Price cards and ledger evidence are append-only.
create or replace function public.reject_studio_credit_record_mutation()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $immutable$
begin
    raise exception 'studio credit pricing snapshots and ledger entries are immutable'
        using errcode = '55000';
end;
$immutable$;

create trigger studio_credit_price_snapshots_immutable
before update or delete on public.studio_credit_price_snapshots
for each row execute function public.reject_studio_credit_record_mutation();

create trigger studio_credit_ledger_immutable
before update or delete on public.studio_credit_ledger
for each row execute function public.reject_studio_credit_record_mutation();

revoke all on function public.reject_studio_credit_record_mutation() from public, anon, authenticated, service_role;

create or replace function public.reserve_studio_credit_hold(
    p_reservation_id uuid,
    p_user_id uuid,
    p_held_microcredits bigint,
    p_price_snapshot_id uuid
)
returns text
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    admission public.ai_admission_reservations%rowtype;
    price public.studio_credit_price_snapshots%rowtype;
    wallet public.studio_credit_wallets%rowtype;
    existing public.studio_credit_holds%rowtype;
begin
    if p_reservation_id is null or p_user_id is null
       or p_held_microcredits is null or p_held_microcredits < 1
       or p_price_snapshot_id is null then
        raise exception 'invalid studio credit hold input' using errcode = '22023';
    end if;

    select * into admission from public.ai_admission_reservations
     where id = p_reservation_id for update;
    if not found or admission.user_id <> p_user_id or admission.status <> 'reserved' then
        return 'admission_not_reservable';
    end if;
    select * into price from public.studio_credit_price_snapshots
     where id = p_price_snapshot_id;
    if not found or price.operation <> admission.operation then
        update public.ai_admission_reservations
           set status = 'failed_no_charge', failure_code = 'price_snapshot_mismatch',
               finished_at = now()
         where id = p_reservation_id;
        return 'price_snapshot_mismatch';
    end if;

    select * into existing from public.studio_credit_holds
     where reservation_id = p_reservation_id for update;
    if found then
        if existing.user_id = p_user_id
           and existing.held_microcredits = p_held_microcredits
           and existing.price_snapshot_id = p_price_snapshot_id
           and existing.status in ('held', 'settled') then
            return 'already_held';
        end if;
        return 'conflict';
    end if;

    select * into wallet from public.studio_credit_wallets
     where user_id = p_user_id for update;
    if not found or wallet.available_microcredits < p_held_microcredits then
        update public.ai_admission_reservations
           set status = 'failed_no_charge', failure_code = 'insufficient_studio_credits',
               finished_at = now()
         where id = p_reservation_id;
        return 'insufficient_funds';
    end if;

    update public.studio_credit_wallets
       set available_microcredits = available_microcredits - p_held_microcredits,
           held_microcredits = held_microcredits + p_held_microcredits,
           updated_at = now()
     where user_id = p_user_id;
    insert into public.studio_credit_holds
        (reservation_id, user_id, price_snapshot_id, held_microcredits, status)
    values (p_reservation_id, p_user_id, p_price_snapshot_id, p_held_microcredits, 'held');
    insert into public.studio_credit_ledger
        (user_id, reservation_id, event_type, available_delta, held_delta, spent_delta)
    values (p_user_id, p_reservation_id, 'hold',
            -p_held_microcredits, p_held_microcredits, 0);
    return 'held';
end;
$$;

-- This RPC atomically records provider usage and settles the customer credit hold.
-- actual_charge_microcredits is calculated by the server from the immutable snapshot.
create or replace function public.settle_ai_admission_with_credits(
    p_reservation_id uuid,
    p_provider text,
    p_model text,
    p_input_tokens integer,
    p_cached_input_tokens integer,
    p_output_tokens integer,
    p_provider_cost_micro_usd bigint,
    p_cost_source text,
    p_actual_charge_microcredits bigint
)
returns text
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    admission public.ai_admission_reservations%rowtype;
    hold public.studio_credit_holds%rowtype;
    price public.studio_credit_price_snapshots%rowtype;
    expected_charge numeric;
begin
    if p_reservation_id is null
       or p_provider is null or length(p_provider) not between 1 and 64
       or p_model is null or length(p_model) not between 1 and 160
       or (p_input_tokens is not null and p_input_tokens < 0)
       or (p_cached_input_tokens is not null and p_cached_input_tokens < 0)
       or (p_output_tokens is not null and p_output_tokens < 0)
       or (p_input_tokens is null and p_cached_input_tokens is not null)
       or (p_input_tokens is not null and p_cached_input_tokens > p_input_tokens)
       or (p_provider_cost_micro_usd is not null and p_provider_cost_micro_usd < 0)
       or (p_cost_source is not null and length(p_cost_source) > 64)
       or p_actual_charge_microcredits is null or p_actual_charge_microcredits < 0 then
        raise exception 'invalid AI credit settlement input' using errcode = '22023';
    end if;

    select * into admission from public.ai_admission_reservations
     where id = p_reservation_id for update;
    if not found then return 'not_found'; end if;

    select * into hold from public.studio_credit_holds
     where reservation_id = p_reservation_id for update;
    if not found then return 'credit_hold_missing'; end if;

    if admission.status = 'settled' and hold.status = 'settled'
       and admission.provider is not distinct from p_provider
       and admission.model is not distinct from p_model
       and admission.input_tokens is not distinct from p_input_tokens
       and admission.cached_input_tokens is not distinct from p_cached_input_tokens
       and admission.output_tokens is not distinct from p_output_tokens
       and admission.provider_cost_micro_usd is not distinct from p_provider_cost_micro_usd
       and admission.cost_source is not distinct from p_cost_source
       and hold.charged_microcredits = p_actual_charge_microcredits then
        return 'already_settled';
    end if;
    if admission.status <> 'reserved' or hold.status <> 'held' then
        return 'conflict';
    end if;
    select * into price from public.studio_credit_price_snapshots
     where id = hold.price_snapshot_id;
    if not found or price.provider <> p_provider or price.model <> p_model
       or price.operation <> admission.operation then
        return 'price_snapshot_mismatch';
    end if;
    if p_input_tokens is null or p_output_tokens is null or p_cached_input_tokens is null then
        return 'usage_unavailable';
    end if;
    if p_cached_input_tokens > 0 and price.cached_input_microcredits_per_million is null then
        return 'usage_unpriced';
    end if;
    expected_charge := ceil((
        ((p_input_tokens - p_cached_input_tokens)::numeric * price.input_microcredits_per_million)
        + (p_cached_input_tokens::numeric * coalesce(price.cached_input_microcredits_per_million, 0))
        + (p_output_tokens::numeric * price.output_microcredits_per_million)
    ) / 1000000);
    if expected_charge > 9223372036854775807 then
        return 'charge_overflow';
    end if;
    if p_actual_charge_microcredits <> expected_charge::bigint then
        return 'charge_calculation_mismatch';
    end if;
    if p_actual_charge_microcredits > hold.held_microcredits then
        return 'charge_exceeds_hold';
    end if;

    update public.ai_admission_reservations
       set status = 'settled', provider = p_provider, model = p_model,
           input_tokens = p_input_tokens, cached_input_tokens = p_cached_input_tokens,
           output_tokens = p_output_tokens, provider_cost_micro_usd = p_provider_cost_micro_usd,
           cost_source = p_cost_source, finished_at = now(), failure_code = null
     where id = p_reservation_id;

    update public.studio_credit_wallets
       set available_microcredits = available_microcredits + (hold.held_microcredits - p_actual_charge_microcredits),
           held_microcredits = held_microcredits - hold.held_microcredits,
           spent_microcredits = spent_microcredits + p_actual_charge_microcredits,
           updated_at = now()
     where user_id = hold.user_id;

    update public.studio_credit_holds
       set status = 'settled', charged_microcredits = p_actual_charge_microcredits,
           finished_at = now()
     where reservation_id = p_reservation_id;

    insert into public.studio_credit_ledger
        (user_id, reservation_id, event_type, available_delta, held_delta, spent_delta)
    values (hold.user_id, p_reservation_id, 'settle',
            hold.held_microcredits - p_actual_charge_microcredits,
            -hold.held_microcredits, p_actual_charge_microcredits);
    return 'settled';
end;
$$;

-- A confirmed pre-provider failure releases the entire hold. Unknown outcomes
-- only change status and deliberately retain the hold for reconciliation.
create or replace function public.mark_ai_admission_outcome_with_credits(
    p_reservation_id uuid,
    p_status text,
    p_failure_code text
)
returns text
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    admission public.ai_admission_reservations%rowtype;
    hold public.studio_credit_holds%rowtype;
begin
    if p_reservation_id is null or p_status is null
       or p_status not in ('failed_no_charge', 'unknown_outcome')
       or p_failure_code is null or length(p_failure_code) not between 1 and 64 then
        raise exception 'invalid AI credit outcome input' using errcode = '22023';
    end if;

    select * into admission from public.ai_admission_reservations
     where id = p_reservation_id for update;
    if not found then return 'not_found'; end if;
    select * into hold from public.studio_credit_holds
     where reservation_id = p_reservation_id for update;
    if not found then return 'credit_hold_missing'; end if;

    if admission.status = p_status and admission.failure_code = p_failure_code
       and ((p_status = 'unknown_outcome' and hold.status = 'unknown_outcome')
         or (p_status = 'failed_no_charge' and hold.status = 'released')) then
        return 'already_marked';
    end if;
    if admission.status <> 'reserved' or hold.status <> 'held' then
        return 'conflict';
    end if;

    if p_status = 'failed_no_charge' then
        update public.studio_credit_wallets
           set available_microcredits = available_microcredits + hold.held_microcredits,
               held_microcredits = held_microcredits - hold.held_microcredits,
               updated_at = now()
         where user_id = hold.user_id;
        update public.studio_credit_holds
           set status = 'released', finished_at = now()
         where reservation_id = p_reservation_id;
        insert into public.studio_credit_ledger
            (user_id, reservation_id, event_type, available_delta, held_delta, spent_delta)
        values (hold.user_id, p_reservation_id, 'release',
                hold.held_microcredits, -hold.held_microcredits, 0);
    else
        update public.studio_credit_holds
           set status = 'unknown_outcome'
         where reservation_id = p_reservation_id;
    end if;

    update public.ai_admission_reservations
       set status = p_status, failure_code = p_failure_code, finished_at = now()
     where id = p_reservation_id;
    return 'marked';
end;
$$;

revoke all on function public.reserve_studio_credit_hold(uuid, uuid, bigint, uuid)
    from public, anon, authenticated;
revoke all on function public.settle_ai_admission_with_credits(uuid, text, text, integer, integer, integer, bigint, text, bigint)
    from public, anon, authenticated;
revoke all on function public.mark_ai_admission_outcome_with_credits(uuid, text, text)
    from public, anon, authenticated;
grant execute on function public.reserve_studio_credit_hold(uuid, uuid, bigint, uuid) to service_role;
grant execute on function public.settle_ai_admission_with_credits(uuid, text, text, integer, integer, integer, bigint, text, bigint) to service_role;
grant execute on function public.mark_ai_admission_outcome_with_credits(uuid, text, text) to service_role;
