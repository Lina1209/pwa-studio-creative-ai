-- PROPOSED ONLY. Do not apply until the production migration baseline is reconciled.
-- Stores opaque request fingerprints only; never prompt text, replies, or credentials.
create table if not exists public.ai_admission_reservations (
    id uuid primary key default gen_random_uuid(),
    user_id uuid not null references auth.users(id) on delete cascade,
    idempotency_key text not null check (idempotency_key ~ '^[0-9a-f]{64}$'),
    request_fingerprint text not null check (request_fingerprint ~ '^[0-9a-f]{64}$'),
    operation text not null check (length(operation) between 1 and 96),
    units integer not null check (units > 0),
    status text not null default 'reserved'
        check (status in ('reserved', 'settled', 'failed_no_charge', 'unknown_outcome')),
    created_at timestamptz not null default now(),
    provider text,
    model text,
    input_tokens integer check (input_tokens is null or input_tokens >= 0),
    cached_input_tokens integer check (cached_input_tokens is null or cached_input_tokens >= 0),
    output_tokens integer check (output_tokens is null or output_tokens >= 0),
    provider_cost_micro_usd bigint check (provider_cost_micro_usd is null or provider_cost_micro_usd >= 0),
    cost_source text,
    failure_code text,
    finished_at timestamptz,
    unique (user_id, operation, idempotency_key)
);
alter table public.ai_admission_reservations enable row level security;
revoke all on table public.ai_admission_reservations from public, anon, authenticated, service_role;

create or replace function public.reserve_ai_admission(
    p_user_id uuid, p_idempotency_key text, p_request_fingerprint text,
    p_operation text, p_units integer
)
returns table(outcome text, reservation_id uuid)
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    inserted_id uuid;
    existing_id uuid;
    existing_fingerprint text;
begin
    if p_user_id is null
       or p_idempotency_key is null
       or p_request_fingerprint is null
       or p_idempotency_key !~ '^[0-9a-f]{64}$'
       or p_request_fingerprint !~ '^[0-9a-f]{64}$'
       or p_operation is null or length(p_operation) not between 1 and 96
       or p_units is null or p_units < 1 then
        raise exception 'invalid AI admission reservation input' using errcode = '22023';
    end if;
    insert into public.ai_admission_reservations
        (user_id, idempotency_key, request_fingerprint, operation, units)
    values (p_user_id, p_idempotency_key, p_request_fingerprint, p_operation, p_units)
    on conflict (user_id, operation, idempotency_key) do nothing
    returning id into inserted_id;
    if inserted_id is not null then
        return query select 'created'::text, inserted_id;
        return;
    end if;
    select id, request_fingerprint into existing_id, existing_fingerprint
      from public.ai_admission_reservations
     where user_id = p_user_id and operation = p_operation
       and idempotency_key = p_idempotency_key
     for update;
    if existing_id is null then
        raise exception 'AI admission reservation conflict could not be resolved';
    end if;
    if existing_fingerprint = p_request_fingerprint then
        return query select 'duplicate'::text, existing_id;
    else
        return query select 'conflict'::text, existing_id;
    end if;
end;
$$;
revoke all on function public.reserve_ai_admission(uuid, text, text, text, integer) from public, anon, authenticated;
grant execute on function public.reserve_ai_admission(uuid, text, text, text, integer) to service_role;


-- Idempotent measured-usage settlement. Provider cost is actual measured provider spend,
-- not the customer price/credit amount; customer pricing is a separate immutable ledger.
create or replace function public.settle_ai_admission(
    p_reservation_id uuid,
    p_provider text,
    p_model text,
    p_input_tokens integer,
    p_cached_input_tokens integer,
    p_output_tokens integer,
    p_provider_cost_micro_usd bigint,
    p_cost_source text
)
returns text
language plpgsql
security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare
    current_row public.ai_admission_reservations%rowtype;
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
       or (p_cost_source is not null and length(p_cost_source) > 64) then
        raise exception 'invalid AI settlement input' using errcode = '22023';
    end if;

    select * into current_row
      from public.ai_admission_reservations
     where id = p_reservation_id
     for update;
    if not found then
        return 'not_found';
    end if;

    if current_row.status = 'settled'
       and current_row.provider is not distinct from p_provider
       and current_row.model is not distinct from p_model
       and current_row.input_tokens is not distinct from p_input_tokens
       and current_row.cached_input_tokens is not distinct from p_cached_input_tokens
       and current_row.output_tokens is not distinct from p_output_tokens
       and current_row.provider_cost_micro_usd is not distinct from p_provider_cost_micro_usd
       and current_row.cost_source is not distinct from p_cost_source then
        return 'already_settled';
    end if;

    if current_row.status <> 'reserved' then
        return 'conflict';
    end if;

    update public.ai_admission_reservations
       set status = 'settled',
           provider = p_provider,
           model = p_model,
           input_tokens = p_input_tokens,
           cached_input_tokens = p_cached_input_tokens,
           output_tokens = p_output_tokens,
           provider_cost_micro_usd = p_provider_cost_micro_usd,
           cost_source = p_cost_source,
           finished_at = now(),
           failure_code = null
     where id = p_reservation_id;
    return 'settled';
end;
$$;

-- Unknown provider outcomes are held for reconciliation; they are never auto-refunded.
create or replace function public.mark_ai_admission_outcome(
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
    current_status text;
    current_failure_code text;
begin
    if p_reservation_id is null
       or p_status is null
       or p_status not in ('failed_no_charge', 'unknown_outcome')
       or p_failure_code is null or length(p_failure_code) not between 1 and 64 then
        raise exception 'invalid AI reservation outcome input' using errcode = '22023';
    end if;

    select status, failure_code into current_status, current_failure_code
      from public.ai_admission_reservations
     where id = p_reservation_id
     for update;
    if not found then
        return 'not_found';
    end if;
    if current_status = p_status and current_failure_code = p_failure_code then
        return 'already_marked';
    end if;
    if current_status = 'settled' then
        return 'already_settled';
    end if;
    if current_status <> 'reserved' then
        return 'conflict';
    end if;

    update public.ai_admission_reservations
       set status = p_status,
           failure_code = p_failure_code,
           finished_at = now()
     where id = p_reservation_id;
    return 'marked';
end;
$$;

revoke all on function public.settle_ai_admission(uuid, text, text, integer, integer, integer, bigint, text)
    from public, anon, authenticated;
revoke all on function public.mark_ai_admission_outcome(uuid, text, text)
    from public, anon, authenticated;
grant execute on function public.settle_ai_admission(uuid, text, text, integer, integer, integer, bigint, text)
    to service_role;
grant execute on function public.mark_ai_admission_outcome(uuid, text, text)
    to service_role;
