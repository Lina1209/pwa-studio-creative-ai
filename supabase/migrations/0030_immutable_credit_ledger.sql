-- PWA Studio: immutable credit ledger, expiring lots and atomic reservations.
-- No public payment integration and no automatic grants are enabled by this migration.

create table if not exists public.credit_lots (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete restrict,
  lot_type text not null check (lot_type in ('free_monthly','subscription','purchased','bonus','admin_adjustment')),
  granted_credits bigint not null check (granted_credits > 0),
  remaining_credits bigint not null check (remaining_credits >= 0 and remaining_credits <= granted_credits),
  reserved_credits bigint not null default 0 check (reserved_credits >= 0 and reserved_credits <= remaining_credits),
  expires_at timestamptz,
  source_ref text,
  created_at timestamptz not null default now(),
  created_by uuid references auth.users(id) on delete set null
);
create unique index if not exists credit_lots_user_source_unique\n  on public.credit_lots(user_id, source_ref) where source_ref is not null;\ncreate index if not exists credit_lots_user_expiry_idx
  on public.credit_lots(user_id, expires_at nulls last, created_at, id)
  where remaining_credits > 0;

create table if not exists public.credit_reservations (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete restrict,
  quote_id uuid not null unique,
  idempotency_key uuid not null unique,
  amount_credits bigint not null check (amount_credits > 0),
  price_version text not null,
  operation_type text not null,
  operation_snapshot jsonb not null default '{}'::jsonb,
  status text not null check (status in ('reserved','settled','released')),
  created_at timestamptz not null default now(),
  finalized_at timestamptz
);
create index if not exists credit_reservations_user_created_idx
  on public.credit_reservations(user_id, created_at desc);

create table if not exists public.credit_reservation_allocations (
  reservation_id uuid not null references public.credit_reservations(id) on delete restrict,
  lot_id uuid not null references public.credit_lots(id) on delete restrict,
  credits bigint not null check (credits > 0),
  primary key (reservation_id, lot_id)
);

create table if not exists public.credit_ledger (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete restrict,
  lot_id uuid references public.credit_lots(id) on delete restrict,
  reservation_id uuid references public.credit_reservations(id) on delete restrict,
  entry_type text not null check (entry_type in ('grant','reserve','release','spend','refund','expire','adjustment')),
  amount_credits bigint not null check (amount_credits <> 0),
  idempotency_key text not null unique,
  description text not null,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
create index if not exists credit_ledger_user_created_idx
  on public.credit_ledger(user_id, created_at desc, id desc);

alter table public.credit_lots enable row level security;
alter table public.credit_reservations enable row level security;
alter table public.credit_reservation_allocations enable row level security;
alter table public.credit_ledger enable row level security;
revoke all on public.credit_lots, public.credit_reservations,
  public.credit_reservation_allocations, public.credit_ledger from public, anon, authenticated;
grant select, insert, update on public.credit_lots to service_role;
grant select, insert, update on public.credit_reservations to service_role;
grant select, insert on public.credit_reservation_allocations to service_role;
grant select, insert on public.credit_ledger to service_role;
revoke update, delete, truncate on public.credit_ledger from public, anon, authenticated, service_role;

create or replace function public.reject_credit_ledger_mutation()
returns trigger language plpgsql set search_path='' as $$
begin
  raise exception 'credit_ledger_is_immutable';
end; $$;
drop trigger if exists credit_ledger_no_update on public.credit_ledger;
create trigger credit_ledger_no_update before update or delete on public.credit_ledger
for each row execute function public.reject_credit_ledger_mutation();

create or replace function public.grant_studio_credits(
  p_user_id uuid, p_lot_type text, p_credits bigint, p_expires_at timestamptz,
  p_source_ref text, p_actor_user_id uuid, p_idempotency_key text
) returns setof public.credit_lots
language plpgsql security invoker set search_path='' as $$
declare v_lot public.credit_lots%rowtype;
begin
  if p_user_id is null or p_actor_user_id is null or p_credits is null or p_credits <= 0
     or p_source_ref is null or length(p_source_ref) < 8\n     or p_idempotency_key is null or length(p_idempotency_key) < 8
     or p_lot_type not in ('free_monthly','subscription','purchased','bonus','admin_adjustment')
     or (p_lot_type in ('free_monthly','subscription','bonus') and p_expires_at is null)
  then raise exception 'invalid_credit_grant'; end if;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_user_id::text || ':' || p_source_ref, 30));
  select l.* into v_lot from public.credit_lots l
    where l.source_ref=p_source_ref and l.user_id=p_user_id and p_source_ref is not null limit 1;
  if found then
    if v_lot.granted_credits <> p_credits or v_lot.lot_type <> p_lot_type then
      raise exception 'credit_grant_conflict';
    end if;
    return next v_lot; return;
  end if;
  insert into public.credit_lots(user_id,lot_type,granted_credits,remaining_credits,
    expires_at,source_ref,created_by)
  values(p_user_id,p_lot_type,p_credits,p_credits,p_expires_at,p_source_ref,p_actor_user_id)
  returning * into v_lot;
  insert into public.credit_ledger(user_id,lot_id,entry_type,amount_credits,
    idempotency_key,description,metadata)
  values(p_user_id,v_lot.id,'grant',p_credits,'grant:'||p_idempotency_key,
    'Начисление кредитов',jsonb_build_object('lot_type',p_lot_type,'source_ref',p_source_ref));
  return next v_lot;
end; $$;

create or replace function public.reserve_studio_credits(
  p_user_id uuid, p_quote_id uuid, p_idempotency_key uuid, p_amount_credits bigint,
  p_price_version text, p_operation_type text, p_operation_snapshot jsonb default '{}'::jsonb
) returns setof public.credit_reservations
language plpgsql security invoker set search_path='' as $$
declare v_existing public.credit_reservations%rowtype; v_lot public.credit_lots%rowtype;
  v_need bigint; v_take bigint; v_res public.credit_reservations%rowtype;
begin
  if p_user_id is null or p_quote_id is null or p_idempotency_key is null
     or p_amount_credits is null or p_amount_credits <= 0
     or p_price_version is null or length(p_price_version)=0
     or p_operation_type is null or length(p_operation_type)=0
     or p_operation_snapshot is null
  then raise exception 'invalid_credit_reservation'; end if;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_user_id::text, 31));
  select * into v_existing from public.credit_reservations
   where idempotency_key=p_idempotency_key or quote_id=p_quote_id limit 1;
  if found then
    if v_existing.user_id <> p_user_id or v_existing.quote_id <> p_quote_id
       or v_existing.amount_credits <> p_amount_credits then
      raise exception 'credit_reservation_conflict';
    end if;
    if v_existing.status='released' then raise exception 'credit_reservation_released'; end if;
    return next v_existing; return;
  end if;
  v_need := p_amount_credits;
  insert into public.credit_reservations(user_id,quote_id,idempotency_key,amount_credits,
    price_version,operation_type,operation_snapshot,status)
  values(p_user_id,p_quote_id,p_idempotency_key,p_amount_credits,p_price_version,
    p_operation_type,p_operation_snapshot,'reserved') returning * into v_res;
  for v_lot in
    select * from public.credit_lots
     where user_id=p_user_id and remaining_credits > reserved_credits
       and (expires_at is null or expires_at > pg_catalog.now())
     order by expires_at asc nulls last, created_at asc, id asc
     for update
  loop
    exit when v_need=0;
    v_take := least(v_need,v_lot.remaining_credits-v_lot.reserved_credits);
    update public.credit_lots set reserved_credits=reserved_credits+v_take where id=v_lot.id;
    insert into public.credit_reservation_allocations(reservation_id,lot_id,credits)
      values(v_res.id,v_lot.id,v_take);
    v_need := v_need-v_take;
  end loop;
  if v_need > 0 then raise exception 'insufficient_credits'; end if;
  insert into public.credit_ledger(user_id,reservation_id,entry_type,amount_credits,
    idempotency_key,description,metadata)
  values(p_user_id,v_res.id,'reserve',-p_amount_credits,'reserve:'||p_idempotency_key::text,
    'Резервирование кредитов',jsonb_build_object('quote_id',p_quote_id,'price_version',p_price_version));
  return next v_res;
end; $$;

create or replace function public.finish_studio_credit_reservation(
  p_quote_id uuid, p_status text, p_reason text default null
) returns setof public.credit_reservations
language plpgsql security invoker set search_path='' as $$
declare v_res public.credit_reservations%rowtype; v_alloc record;
begin
  if p_status not in ('settled','released') then raise exception 'invalid_credit_final_status'; end if;
  select * into v_res from public.credit_reservations where quote_id=p_quote_id for update;
  if not found then raise exception 'credit_reservation_not_found'; end if;
  if v_res.status <> 'reserved' then
    if v_res.status=p_status then return next v_res; return; end if;
    raise exception 'credit_reservation_already_finalized';
  end if;
  for v_alloc in
    select a.lot_id,a.credits from public.credit_reservation_allocations a
    where a.reservation_id=v_res.id order by a.lot_id
  loop
    if p_status='settled' then
      update public.credit_lots set reserved_credits=reserved_credits-v_alloc.credits,
        remaining_credits=remaining_credits-v_alloc.credits where id=v_alloc.lot_id
        and reserved_credits >= v_alloc.credits and remaining_credits >= v_alloc.credits;
    else
      update public.credit_lots set reserved_credits=reserved_credits-v_alloc.credits
        where id=v_alloc.lot_id and reserved_credits >= v_alloc.credits;
    end if;
    if not found then raise exception 'credit_lot_allocation_inconsistent'; end if;
  end loop;
  update public.credit_reservations set status=p_status,finalized_at=pg_catalog.now()
    where id=v_res.id returning * into v_res;
  if p_status='settled' then
    insert into public.credit_ledger(user_id,reservation_id,entry_type,amount_credits,
      idempotency_key,description,metadata)
    values(v_res.user_id,v_res.id,'spend',-v_res.amount_credits,
      'spend:'||v_res.id::text,'Списание за AI-операцию',jsonb_build_object('reason',left(coalesce(p_reason,''),200)));
  else
    insert into public.credit_ledger(user_id,reservation_id,entry_type,amount_credits,
      idempotency_key,description,metadata)
    values(v_res.user_id,v_res.id,'release',v_res.amount_credits,
      'release:'||v_res.id::text,'Возврат неиспользованного резерва',jsonb_build_object('reason',left(coalesce(p_reason,''),200)));
  end if;
  return next v_res;
end; $$;

revoke all on function public.grant_studio_credits(uuid,text,bigint,timestamptz,text,uuid,text) from public,anon,authenticated;
revoke all on function public.reserve_studio_credits(uuid,uuid,uuid,bigint,text,text,jsonb) from public,anon,authenticated;
revoke all on function public.finish_studio_credit_reservation(uuid,text,text) from public,anon,authenticated;
grant execute on function public.grant_studio_credits(uuid,text,bigint,timestamptz,text,uuid,text) to service_role;
grant execute on function public.reserve_studio_credits(uuid,uuid,uuid,bigint,text,text,jsonb) to service_role;
grant execute on function public.finish_studio_credit_reservation(uuid,text,text) to service_role;
