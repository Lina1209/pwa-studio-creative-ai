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
    unique (user_id, operation, idempotency_key)
);
alter table public.ai_admission_reservations enable row level security;
revoke all on table public.ai_admission_reservations from public, anon, authenticated;
grant select, insert, update, delete on table public.ai_admission_reservations to service_role;

create or replace function public.reserve_ai_admission(
    p_user_id uuid, p_idempotency_key text, p_request_fingerprint text,
    p_operation text, p_units integer
)
returns table(outcome text, reservation_id uuid)
language plpgsql security definer
set search_path = public, pg_temp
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
