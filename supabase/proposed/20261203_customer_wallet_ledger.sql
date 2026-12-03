-- PROPOSED ONLY. Never apply until the production migration baseline is reconciled
-- and the wallet model, tariff policy, and payment provider are explicitly approved.
-- All public operations are service-role RPC only. No direct table access.
-- Customer CREDIT units are separate from provider micro-USD spend.

create table if not exists public.customer_wallet_accounts (
    owner_id uuid primary key references auth.users(id) on delete restrict,
    available_credits bigint not null default 0 check (available_credits >= 0),
    held_credits bigint not null default 0 check (held_credits >= 0),
    spent_credits bigint not null default 0 check (spent_credits >= 0),
    updated_at timestamptz not null default now()
);

create table if not exists public.customer_wallet_holds (
    id uuid primary key default gen_random_uuid(),
    owner_id uuid not null references auth.users(id) on delete restrict,
    idempotency_key text not null check (idempotency_key ~ '^[0-9a-f]{64}$'),
    request_fingerprint text not null check (request_fingerprint ~ '^[0-9a-f]{64}$'),
    quote_id text not null check (length(quote_id) between 1 and 128),
    price_snapshot_id text not null check (length(price_snapshot_id) between 1 and 128),
    price_snapshot_version integer not null check (price_snapshot_version > 0),
    held_credits bigint not null check (held_credits >= 0),
    captured_credits bigint not null default 0 check (captured_credits >= 0),
    state text not null default 'held'
      check (state in ('held','captured','released')),
    outcome_status text not null default 'pending'
      check (outcome_status in ('pending','unknown','confirmed_success','confirmed_failure')),
    created_at timestamptz not null default now(),
    finished_at timestamptz,
    unique(owner_id, idempotency_key),
    check (captured_credits <= held_credits),
    check ((state = 'captured' and outcome_status = 'confirmed_success')
        or (state = 'released' and outcome_status = 'confirmed_failure')
        or (state = 'held' and outcome_status in ('pending','unknown')))
);

create table if not exists public.customer_wallet_ledger (
    id bigint generated always as identity primary key,
    owner_id uuid not null references auth.users(id) on delete restrict,
    event_key text not null check (length(event_key) between 16 and 160),
    event_type text not null check (event_type in (
      'purchase_credit','admin_grant','promotional_grant','refund_credit',
      'generation_hold','generation_capture','generation_release'
    )),
    available_delta bigint not null default 0,
    held_delta bigint not null default 0,
    spent_delta bigint not null default 0,
    hold_id uuid references public.customer_wallet_holds(id) on delete restrict,
    external_event_id text,
    payment_provider text,
    price_snapshot_id text,
    price_snapshot_version integer,
    note_code text,
    created_at timestamptz not null default now(),
    unique(owner_id, event_key),
    check (available_delta <> 0 or held_delta <> 0 or spent_delta <> 0),
    check ((event_type in ('generation_hold','generation_capture','generation_release')
            and hold_id is not null)
        or (event_type not in ('generation_hold','generation_capture','generation_release')
            and hold_id is null)),
    check ((event_type = 'purchase_credit' and external_event_id is not null
            and payment_provider is not null)
        or event_type <> 'purchase_credit')
);

create unique index if not exists customer_wallet_payment_event_unique
  on public.customer_wallet_ledger(payment_provider, external_event_id)
  where external_event_id is not null;

alter table public.customer_wallet_accounts enable row level security;
alter table public.customer_wallet_holds enable row level security;
alter table public.customer_wallet_ledger enable row level security;
revoke all on public.customer_wallet_accounts, public.customer_wallet_holds,
  public.customer_wallet_ledger from public, anon, authenticated, service_role;

-- Trusted backend only. Payment webhook must verify provider signature before calling this RPC.
create or replace function public.apply_customer_wallet_credit_event(
    p_owner_id uuid, p_event_key text, p_event_type text, p_credits bigint,
    p_external_event_id text default null, p_payment_provider text default null,
    p_note_code text default null
) returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_existing public.customer_wallet_ledger%rowtype;
begin
  if p_owner_id is null or p_event_key is null or length(p_event_key) not between 16 and 160
     or p_event_type is null or p_event_type not in ('purchase_credit','admin_grant','promotional_grant','refund_credit')
     or p_credits is null or p_credits <= 0 or p_credits > 1000000000
     or (p_event_type = 'purchase_credit' and
         (p_external_event_id is null or length(p_external_event_id) not between 1 and 200
          or p_payment_provider is null or length(p_payment_provider) not between 1 and 64))
     or (p_event_type <> 'purchase_credit' and p_external_event_id is not null) then
    raise exception 'invalid wallet credit event' using errcode='22023';
  end if;

  insert into public.customer_wallet_accounts(owner_id) values (p_owner_id)
    on conflict(owner_id) do nothing;
  perform 1 from public.customer_wallet_accounts where owner_id=p_owner_id for update;

  select * into v_existing from public.customer_wallet_ledger
   where owner_id=p_owner_id and event_key=p_event_key;
  if found then
    if v_existing.event_type=p_event_type and v_existing.available_delta=p_credits
       and v_existing.external_event_id is not distinct from p_external_event_id
       and v_existing.payment_provider is not distinct from p_payment_provider then
      return 'already_applied';
    end if;
    return 'conflict';
  end if;

  if p_event_type='purchase_credit' and exists (
    select 1 from public.customer_wallet_ledger
     where payment_provider=p_payment_provider and external_event_id=p_external_event_id
  ) then return 'external_event_conflict'; end if;

  update public.customer_wallet_accounts
     set available_credits=available_credits+p_credits, updated_at=now()
   where owner_id=p_owner_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,external_event_id,
    payment_provider,note_code
  ) values (
    p_owner_id,p_event_key,p_event_type,p_credits,p_external_event_id,
    p_payment_provider,p_note_code
  );
  return 'applied';
end;
$$;

create or replace function public.reserve_customer_wallet_credits(
    p_owner_id uuid, p_idempotency_key text, p_request_fingerprint text,
    p_quote_id text, p_price_snapshot_id text, p_price_snapshot_version integer,
    p_credits bigint
) returns table(outcome text, hold_id uuid)
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_hold public.customer_wallet_holds%rowtype; v_id uuid;
begin
  if p_owner_id is null or p_idempotency_key is null or p_idempotency_key !~ '^[0-9a-f]{64}
     or p_quote_id is null or length(p_quote_id) not between 1 and 128
     or p_price_snapshot_id is null or length(p_price_snapshot_id) not between 1 and 128
     or p_price_snapshot_version is null or p_price_snapshot_version < 1
     or p_credits is null or p_credits <= 0 or p_credits > 1000000000 then
    raise exception 'invalid wallet reservation' using errcode='22023';
  end if;
  insert into public.customer_wallet_accounts(owner_id) values(p_owner_id)
    on conflict(owner_id) do nothing;
  perform 1 from public.customer_wallet_accounts where owner_id=p_owner_id for update;

  select * into v_hold from public.customer_wallet_holds
   where owner_id=p_owner_id and idempotency_key=p_idempotency_key for update;
  if found then
    if v_hold.request_fingerprint=p_request_fingerprint and v_hold.quote_id=p_quote_id
       and v_hold.price_snapshot_id=p_price_snapshot_id
       and v_hold.price_snapshot_version=p_price_snapshot_version
       and v_hold.held_credits=p_credits then
      return query select 'duplicate'::text,v_hold.id; return;
    end if;
    return query select 'conflict'::text,v_hold.id; return;
  end if;

  update public.customer_wallet_accounts
     set available_credits=available_credits-p_credits,
         held_credits=held_credits+p_credits, updated_at=now()
   where owner_id=p_owner_id and available_credits>=p_credits;
  if not found then return query select 'insufficient_balance'::text,null::uuid; return; end if;

  insert into public.customer_wallet_holds(
    owner_id,idempotency_key,request_fingerprint,quote_id,price_snapshot_id,
    price_snapshot_version,held_credits
  ) values (
    p_owner_id,p_idempotency_key,p_request_fingerprint,p_quote_id,p_price_snapshot_id,
    p_price_snapshot_version,p_credits
  ) returning id into v_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,hold_id,
    price_snapshot_id,price_snapshot_version
  ) values (
    p_owner_id,'hold:'||v_id::text,'generation_hold',-p_credits,p_credits,v_id,
    p_price_snapshot_id,p_price_snapshot_version
  );
  return query select 'reserved'::text,v_id;
end;
$$;

create or replace function public.capture_customer_wallet_hold(
    p_hold_id uuid, p_actual_credits bigint
) returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_hold public.customer_wallet_holds%rowtype; v_unused bigint; v_owner_id uuid;
begin
  if p_hold_id is null or p_actual_credits is null or p_actual_credits < 0 then
    raise exception 'invalid wallet capture' using errcode='22023';
  end if;
  select owner_id into v_owner_id from public.customer_wallet_holds where id=p_hold_id;
  if not found then return 'not_found'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_owner_id for update;
  select * into v_hold from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  if v_hold.state='captured' then
    if v_hold.captured_credits=p_actual_credits then return 'already_captured'; end if;
    return 'conflict';
  end if;
  if v_hold.state<>'held' or p_actual_credits>v_hold.held_credits
     or v_hold.outcome_status='unknown' then return 'conflict'; end if;
  v_unused:=v_hold.held_credits-p_actual_credits;
  update public.customer_wallet_accounts
     set available_credits=available_credits+v_unused,
         held_credits=held_credits-v_hold.held_credits,
         spent_credits=spent_credits+p_actual_credits, updated_at=now()
   where owner_id=v_hold.owner_id and held_credits>=v_hold.held_credits;
  if not found then raise exception 'wallet held balance invariant failed'; end if;
  update public.customer_wallet_holds
     set state='captured',outcome_status='confirmed_success',
         captured_credits=p_actual_credits,finished_at=now()
   where id=p_hold_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,spent_delta,hold_id,
    price_snapshot_id,price_snapshot_version
  ) values (
    v_hold.owner_id,'capture:'||p_hold_id::text,'generation_capture',
    v_unused,-v_hold.held_credits,p_actual_credits,p_hold_id,
    v_hold.price_snapshot_id,v_hold.price_snapshot_version
  );
  return 'captured';
end;
$$;

create or replace function public.release_customer_wallet_hold(
    p_hold_id uuid, p_reason_code text
) returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_hold public.customer_wallet_holds%rowtype; v_owner_id uuid;
begin
  if p_hold_id is null or p_reason_code is null
     or p_reason_code not in ('preflight_failed','provider_confirmed_failure','owner_cancelled_before_submit') then
    raise exception 'invalid wallet release reason' using errcode='22023';
  end if;
  select owner_id into v_owner_id from public.customer_wallet_holds where id=p_hold_id;
  if not found then return 'not_found'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_owner_id for update;
  select * into v_hold from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  if v_hold.state='released' then return 'already_released'; end if;
  if v_hold.state<>'held' or v_hold.outcome_status='unknown' then return 'conflict'; end if;
  update public.customer_wallet_accounts
     set available_credits=available_credits+v_hold.held_credits,
         held_credits=held_credits-v_hold.held_credits, updated_at=now()
   where owner_id=v_hold.owner_id and held_credits>=v_hold.held_credits;
  if not found then raise exception 'wallet held balance invariant failed'; end if;
  update public.customer_wallet_holds
     set state='released',outcome_status='confirmed_failure',finished_at=now()
   where id=p_hold_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,hold_id,
    price_snapshot_id,price_snapshot_version,note_code
  ) values (
    v_hold.owner_id,'release:'||p_hold_id::text,'generation_release',
    v_hold.held_credits,-v_hold.held_credits,p_hold_id,
    v_hold.price_snapshot_id,v_hold.price_snapshot_version,p_reason_code
  );
  return 'released';
end;
$$;

create or replace function public.mark_customer_wallet_hold_unknown(p_hold_id uuid)
returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_state text; v_outcome text; v_owner_id uuid;
begin
  select owner_id into v_owner_id from public.customer_wallet_holds where id=p_hold_id;
  if not found then return 'not_found'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_owner_id for update;
  select state,outcome_status into v_state,v_outcome
    from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  if v_state<>'held' then return 'conflict'; end if;
  if v_outcome='unknown' then return 'already_unknown'; end if;
  update public.customer_wallet_holds set outcome_status='unknown' where id=p_hold_id;
  return 'marked_unknown';
end;
$$;

-- Prevent accidental direct reads/writes, including from service_role; backend uses RPC only.
revoke all on function public.apply_customer_wallet_credit_event(uuid,text,text,bigint,text,text,text)
  from public,anon,authenticated;
revoke all on function public.reserve_customer_wallet_credits(uuid,text,text,text,text,integer,bigint)
  from public,anon,authenticated;
revoke all on function public.capture_customer_wallet_hold(uuid,bigint)
  from public,anon,authenticated;
revoke all on function public.release_customer_wallet_hold(uuid,text)
  from public,anon,authenticated;
revoke all on function public.mark_customer_wallet_hold_unknown(uuid)
  from public,anon,authenticated;
grant execute on function public.apply_customer_wallet_credit_event(uuid,text,text,bigint,text,text,text) to service_role;
grant execute on function public.reserve_customer_wallet_credits(uuid,text,text,text,text,integer,bigint) to service_role;
grant execute on function public.capture_customer_wallet_hold(uuid,bigint) to service_role;
grant execute on function public.release_customer_wallet_hold(uuid,text) to service_role;
grant execute on function public.mark_customer_wallet_hold_unknown(uuid) to service_role;

     or p_request_fingerprint is null or p_request_fingerprint !~ '^[0-9a-f]{64}
     or p_quote_id is null or length(p_quote_id) not between 1 and 128
     or p_price_snapshot_id is null or length(p_price_snapshot_id) not between 1 and 128
     or p_price_snapshot_version is null or p_price_snapshot_version < 1
     or p_credits is null or p_credits < 0 or p_credits > 1000000000 then
    raise exception 'invalid wallet reservation' using errcode='22023';
  end if;
  insert into public.customer_wallet_accounts(owner_id) values(p_owner_id)
    on conflict(owner_id) do nothing;
  perform 1 from public.customer_wallet_accounts where owner_id=p_owner_id for update;

  select * into v_hold from public.customer_wallet_holds
   where owner_id=p_owner_id and idempotency_key=p_idempotency_key for update;
  if found then
    if v_hold.request_fingerprint=p_request_fingerprint and v_hold.quote_id=p_quote_id
       and v_hold.price_snapshot_id=p_price_snapshot_id
       and v_hold.price_snapshot_version=p_price_snapshot_version
       and v_hold.held_credits=p_credits then
      return query select 'duplicate'::text,v_hold.id; return;
    end if;
    return query select 'conflict'::text,v_hold.id; return;
  end if;

  update public.customer_wallet_accounts
     set available_credits=available_credits-p_credits,
         held_credits=held_credits+p_credits, updated_at=now()
   where owner_id=p_owner_id and available_credits>=p_credits;
  if not found then return query select 'insufficient_balance'::text,null::uuid; return; end if;

  insert into public.customer_wallet_holds(
    owner_id,idempotency_key,request_fingerprint,quote_id,price_snapshot_id,
    price_snapshot_version,held_credits
  ) values (
    p_owner_id,p_idempotency_key,p_request_fingerprint,p_quote_id,p_price_snapshot_id,
    p_price_snapshot_version,p_credits
  ) returning id into v_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,hold_id,
    price_snapshot_id,price_snapshot_version
  ) values (
    p_owner_id,'hold:'||v_id::text,'generation_hold',-p_credits,p_credits,v_id,
    p_price_snapshot_id,p_price_snapshot_version
  );
  return query select 'reserved'::text,v_id;
end;
$$;

create or replace function public.capture_customer_wallet_hold(
    p_hold_id uuid, p_actual_credits bigint
) returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_hold public.customer_wallet_holds%rowtype; v_unused bigint;
begin
  if p_hold_id is null or p_actual_credits is null or p_actual_credits < 0 then
    raise exception 'invalid wallet capture' using errcode='22023';
  end if;
  select * into v_hold from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_hold.owner_id for update;
  if v_hold.state='captured' then
    if v_hold.captured_credits=p_actual_credits then return 'already_captured'; end if;
    return 'conflict';
  end if;
  if v_hold.state<>'held' or p_actual_credits>v_hold.held_credits
     or v_hold.outcome_status='unknown' then return 'conflict'; end if;
  v_unused:=v_hold.held_credits-p_actual_credits;
  update public.customer_wallet_accounts
     set available_credits=available_credits+v_unused,
         held_credits=held_credits-v_hold.held_credits,
         spent_credits=spent_credits+p_actual_credits, updated_at=now()
   where owner_id=v_hold.owner_id and held_credits>=v_hold.held_credits;
  if not found then raise exception 'wallet held balance invariant failed'; end if;
  update public.customer_wallet_holds
     set state='captured',outcome_status='confirmed_success',
         captured_credits=p_actual_credits,finished_at=now()
   where id=p_hold_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,spent_delta,hold_id,
    price_snapshot_id,price_snapshot_version
  ) values (
    v_hold.owner_id,'capture:'||p_hold_id::text,'generation_capture',
    v_unused,-v_hold.held_credits,p_actual_credits,p_hold_id,
    v_hold.price_snapshot_id,v_hold.price_snapshot_version
  );
  return 'captured';
end;
$$;

create or replace function public.release_customer_wallet_hold(
    p_hold_id uuid, p_reason_code text
) returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_hold public.customer_wallet_holds%rowtype;
begin
  if p_hold_id is null or p_reason_code is null
     or p_reason_code not in ('preflight_failed','provider_confirmed_failure','owner_cancelled_before_submit') then
    raise exception 'invalid wallet release reason' using errcode='22023';
  end if;
  select * into v_hold from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_hold.owner_id for update;
  if v_hold.state='released' then return 'already_released'; end if;
  if v_hold.state<>'held' or v_hold.outcome_status='unknown' then return 'conflict'; end if;
  update public.customer_wallet_accounts
     set available_credits=available_credits+v_hold.held_credits,
         held_credits=held_credits-v_hold.held_credits, updated_at=now()
   where owner_id=v_hold.owner_id and held_credits>=v_hold.held_credits;
  if not found then raise exception 'wallet held balance invariant failed'; end if;
  update public.customer_wallet_holds
     set state='released',outcome_status='confirmed_failure',finished_at=now()
   where id=p_hold_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,hold_id,
    price_snapshot_id,price_snapshot_version,note_code
  ) values (
    v_hold.owner_id,'release:'||p_hold_id::text,'generation_release',
    v_hold.held_credits,-v_hold.held_credits,p_hold_id,
    v_hold.price_snapshot_id,v_hold.price_snapshot_version,p_reason_code
  );
  return 'released';
end;
$$;

create or replace function public.mark_customer_wallet_hold_unknown(p_hold_id uuid)
returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_state text; v_outcome text;
begin
  select state,outcome_status into v_state,v_outcome
    from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  if v_state<>'held' then return 'conflict'; end if;
  if v_outcome='unknown' then return 'already_unknown'; end if;
  update public.customer_wallet_holds set outcome_status='unknown' where id=p_hold_id;
  return 'marked_unknown';
end;
$$;

-- Prevent accidental direct reads/writes, including from service_role; backend uses RPC only.
revoke all on function public.apply_customer_wallet_credit_event(uuid,text,text,bigint,text,text,text)
  from public,anon,authenticated;
revoke all on function public.reserve_customer_wallet_credits(uuid,text,text,text,text,integer,bigint)
  from public,anon,authenticated;
revoke all on function public.capture_customer_wallet_hold(uuid,bigint)
  from public,anon,authenticated;
revoke all on function public.release_customer_wallet_hold(uuid,text)
  from public,anon,authenticated;
revoke all on function public.mark_customer_wallet_hold_unknown(uuid)
  from public,anon,authenticated;
grant execute on function public.apply_customer_wallet_credit_event(uuid,text,text,bigint,text,text,text) to service_role;
grant execute on function public.reserve_customer_wallet_credits(uuid,text,text,text,text,integer,bigint) to service_role;
grant execute on function public.capture_customer_wallet_hold(uuid,bigint) to service_role;
grant execute on function public.release_customer_wallet_hold(uuid,text) to service_role;
grant execute on function public.mark_customer_wallet_hold_unknown(uuid) to service_role;

     or p_quote_id is null or length(p_quote_id) not between 1 and 128
     or p_price_snapshot_id is null or length(p_price_snapshot_id) not between 1 and 128
     or p_price_snapshot_version is null or p_price_snapshot_version < 1
     or p_credits is null or p_credits < 0 or p_credits > 1000000000 then
    raise exception 'invalid wallet reservation' using errcode='22023';
  end if;
  insert into public.customer_wallet_accounts(owner_id) values(p_owner_id)
    on conflict(owner_id) do nothing;
  perform 1 from public.customer_wallet_accounts where owner_id=p_owner_id for update;

  select * into v_hold from public.customer_wallet_holds
   where owner_id=p_owner_id and idempotency_key=p_idempotency_key for update;
  if found then
    if v_hold.request_fingerprint=p_request_fingerprint and v_hold.quote_id=p_quote_id
       and v_hold.price_snapshot_id=p_price_snapshot_id
       and v_hold.price_snapshot_version=p_price_snapshot_version
       and v_hold.held_credits=p_credits then
      return query select 'duplicate'::text,v_hold.id; return;
    end if;
    return query select 'conflict'::text,v_hold.id; return;
  end if;

  update public.customer_wallet_accounts
     set available_credits=available_credits-p_credits,
         held_credits=held_credits+p_credits, updated_at=now()
   where owner_id=p_owner_id and available_credits>=p_credits;
  if not found then return query select 'insufficient_balance'::text,null::uuid; return; end if;

  insert into public.customer_wallet_holds(
    owner_id,idempotency_key,request_fingerprint,quote_id,price_snapshot_id,
    price_snapshot_version,held_credits
  ) values (
    p_owner_id,p_idempotency_key,p_request_fingerprint,p_quote_id,p_price_snapshot_id,
    p_price_snapshot_version,p_credits
  ) returning id into v_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,hold_id,
    price_snapshot_id,price_snapshot_version
  ) values (
    p_owner_id,'hold:'||v_id::text,'generation_hold',-p_credits,p_credits,v_id,
    p_price_snapshot_id,p_price_snapshot_version
  );
  return query select 'reserved'::text,v_id;
end;
$$;

create or replace function public.capture_customer_wallet_hold(
    p_hold_id uuid, p_actual_credits bigint
) returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_hold public.customer_wallet_holds%rowtype; v_unused bigint;
begin
  if p_hold_id is null or p_actual_credits is null or p_actual_credits < 0 then
    raise exception 'invalid wallet capture' using errcode='22023';
  end if;
  select * into v_hold from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_hold.owner_id for update;
  if v_hold.state='captured' then
    if v_hold.captured_credits=p_actual_credits then return 'already_captured'; end if;
    return 'conflict';
  end if;
  if v_hold.state<>'held' or p_actual_credits>v_hold.held_credits
     or v_hold.outcome_status='unknown' then return 'conflict'; end if;
  v_unused:=v_hold.held_credits-p_actual_credits;
  update public.customer_wallet_accounts
     set available_credits=available_credits+v_unused,
         held_credits=held_credits-v_hold.held_credits,
         spent_credits=spent_credits+p_actual_credits, updated_at=now()
   where owner_id=v_hold.owner_id and held_credits>=v_hold.held_credits;
  if not found then raise exception 'wallet held balance invariant failed'; end if;
  update public.customer_wallet_holds
     set state='captured',outcome_status='confirmed_success',
         captured_credits=p_actual_credits,finished_at=now()
   where id=p_hold_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,spent_delta,hold_id,
    price_snapshot_id,price_snapshot_version
  ) values (
    v_hold.owner_id,'capture:'||p_hold_id::text,'generation_capture',
    v_unused,-v_hold.held_credits,p_actual_credits,p_hold_id,
    v_hold.price_snapshot_id,v_hold.price_snapshot_version
  );
  return 'captured';
end;
$$;

create or replace function public.release_customer_wallet_hold(
    p_hold_id uuid, p_reason_code text
) returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_hold public.customer_wallet_holds%rowtype;
begin
  if p_hold_id is null or p_reason_code is null
     or p_reason_code not in ('preflight_failed','provider_confirmed_failure','owner_cancelled_before_submit') then
    raise exception 'invalid wallet release reason' using errcode='22023';
  end if;
  select * into v_hold from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  perform 1 from public.customer_wallet_accounts where owner_id=v_hold.owner_id for update;
  if v_hold.state='released' then return 'already_released'; end if;
  if v_hold.state<>'held' or v_hold.outcome_status='unknown' then return 'conflict'; end if;
  update public.customer_wallet_accounts
     set available_credits=available_credits+v_hold.held_credits,
         held_credits=held_credits-v_hold.held_credits, updated_at=now()
   where owner_id=v_hold.owner_id and held_credits>=v_hold.held_credits;
  if not found then raise exception 'wallet held balance invariant failed'; end if;
  update public.customer_wallet_holds
     set state='released',outcome_status='confirmed_failure',finished_at=now()
   where id=p_hold_id;
  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,hold_id,
    price_snapshot_id,price_snapshot_version,note_code
  ) values (
    v_hold.owner_id,'release:'||p_hold_id::text,'generation_release',
    v_hold.held_credits,-v_hold.held_credits,p_hold_id,
    v_hold.price_snapshot_id,v_hold.price_snapshot_version,p_reason_code
  );
  return 'released';
end;
$$;

create or replace function public.mark_customer_wallet_hold_unknown(p_hold_id uuid)
returns text
language plpgsql security definer
set search_path = pg_catalog, public, pg_temp
as $$
declare v_state text; v_outcome text;
begin
  select state,outcome_status into v_state,v_outcome
    from public.customer_wallet_holds where id=p_hold_id for update;
  if not found then return 'not_found'; end if;
  if v_state<>'held' then return 'conflict'; end if;
  if v_outcome='unknown' then return 'already_unknown'; end if;
  update public.customer_wallet_holds set outcome_status='unknown' where id=p_hold_id;
  return 'marked_unknown';
end;
$$;

-- Prevent accidental direct reads/writes, including from service_role; backend uses RPC only.
revoke all on function public.apply_customer_wallet_credit_event(uuid,text,text,bigint,text,text,text)
  from public,anon,authenticated;
revoke all on function public.reserve_customer_wallet_credits(uuid,text,text,text,text,integer,bigint)
  from public,anon,authenticated;
revoke all on function public.capture_customer_wallet_hold(uuid,bigint)
  from public,anon,authenticated;
revoke all on function public.release_customer_wallet_hold(uuid,text)
  from public,anon,authenticated;
revoke all on function public.mark_customer_wallet_hold_unknown(uuid)
  from public,anon,authenticated;
grant execute on function public.apply_customer_wallet_credit_event(uuid,text,text,bigint,text,text,text) to service_role;
grant execute on function public.reserve_customer_wallet_credits(uuid,text,text,text,text,integer,bigint) to service_role;
grant execute on function public.capture_customer_wallet_hold(uuid,bigint) to service_role;
grant execute on function public.release_customer_wallet_hold(uuid,text) to service_role;
grant execute on function public.mark_customer_wallet_hold_unknown(uuid) to service_role;
