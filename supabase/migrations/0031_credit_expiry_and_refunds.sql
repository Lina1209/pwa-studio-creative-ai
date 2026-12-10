-- Safe expiry and auditable credit compensation.
-- Expiry never consumes reserved credits. Repeated batches can expire newly released
-- portions of an already-expired lot using a remainder-specific idempotency key.

create table if not exists public.credit_refunds (
  id uuid primary key default gen_random_uuid(),
  reservation_id uuid not null unique references public.credit_reservations(id) on delete restrict,
  user_id uuid not null references auth.users(id) on delete restrict,
  refund_lot_id uuid not null unique references public.credit_lots(id) on delete restrict,
  credits bigint not null check (credits > 0),
  actor_user_id uuid not null references auth.users(id) on delete restrict,
  reason text not null check (length(btrim(reason)) between 3 and 500),
  idempotency_key text not null unique,
  created_at timestamptz not null default now()
);
alter table public.credit_refunds enable row level security;
revoke all on public.credit_refunds from public, anon, authenticated;
grant select, insert on public.credit_refunds to service_role;

create or replace function public.expire_studio_credit_lots(p_batch_size integer default 100)
returns table(processed_lots integer, expired_credits bigint)
language plpgsql security invoker set search_path='' as $$
declare v_lot public.credit_lots%rowtype; v_expire bigint; v_count integer := 0; v_total bigint := 0;
begin
  if p_batch_size is null or p_batch_size < 1 or p_batch_size > 500 then
    raise exception 'invalid_expiry_batch_size';
  end if;
  for v_lot in
    select l.* from public.credit_lots l
    where l.expires_at is not null and l.expires_at <= pg_catalog.now()
      and l.remaining_credits > l.reserved_credits
    order by l.expires_at, l.id
    for update skip locked
    limit p_batch_size
  loop
    v_expire := v_lot.remaining_credits - v_lot.reserved_credits;
    if v_expire > 0 then
      update public.credit_lots
        set remaining_credits = reserved_credits
        where id = v_lot.id
          and remaining_credits = v_lot.remaining_credits
          and reserved_credits = v_lot.reserved_credits;
      if found then
        insert into public.credit_ledger(user_id, lot_id, entry_type, amount_credits,
          idempotency_key, description, metadata)
        values(v_lot.user_id, v_lot.id, 'expire', -v_expire,
          'expire:' || v_lot.id::text || ':' || v_lot.remaining_credits::text,
          'Истечение срока действия кредитов',
          jsonb_build_object('expires_at', v_lot.expires_at, 'reserved_preserved', v_lot.reserved_credits));
        v_count := v_count + 1;
        v_total := v_total + v_expire;
      end if;
    end if;
  end loop;
  return query select v_count, v_total;
end; $$;

create or replace function public.refund_studio_credit_reservation(
  p_quote_id uuid, p_actor_user_id uuid, p_reason text, p_idempotency_key text
) returns setof public.credit_refunds
language plpgsql security invoker set search_path='' as $$
declare v_res public.credit_reservations%rowtype; v_ref public.credit_refunds%rowtype;
  v_lot public.credit_lots%rowtype; v_existing public.credit_refunds%rowtype;
begin
  if p_quote_id is null or p_actor_user_id is null
     or p_reason is null or length(btrim(p_reason)) < 3 or length(p_reason) > 500
     or p_idempotency_key is null or length(p_idempotency_key) < 8
  then raise exception 'invalid_credit_refund'; end if;

  select * into v_res from public.credit_reservations
    where quote_id = p_quote_id for update;
  if not found then raise exception 'credit_reservation_not_found'; end if;

  select * into v_existing from public.credit_refunds
    where reservation_id = v_res.id or idempotency_key = p_idempotency_key limit 1;
  if found then
    if v_existing.reservation_id <> v_res.id
       or v_existing.idempotency_key <> p_idempotency_key then
      raise exception 'credit_refund_conflict';
    end if;
    return next v_existing; return;
  end if;
  if v_res.status <> 'settled' then raise exception 'credit_refund_requires_settled'; end if;

  insert into public.credit_lots(user_id, lot_type, granted_credits, remaining_credits,
    reserved_credits, expires_at, source_ref, created_by)
  values(v_res.user_id, 'admin_adjustment', v_res.amount_credits, v_res.amount_credits,
    0, null, 'refund:' || v_res.id::text, p_actor_user_id)
  returning * into v_lot;

  insert into public.credit_ledger(user_id, lot_id, reservation_id, entry_type,
    amount_credits, idempotency_key, description, metadata)
  values(v_res.user_id, v_lot.id, v_res.id, 'refund', v_res.amount_credits,
    'refund:' || p_idempotency_key, 'Компенсационный возврат кредитов',
    jsonb_build_object('reason', btrim(p_reason), 'actor_user_id', p_actor_user_id));

  insert into public.credit_refunds(reservation_id, user_id, refund_lot_id,
    credits, actor_user_id, reason, idempotency_key)
  values(v_res.id, v_res.user_id, v_lot.id, v_res.amount_credits,
    p_actor_user_id, btrim(p_reason), p_idempotency_key)
  returning * into v_ref;
  return next v_ref;
end; $$;

revoke all on function public.expire_studio_credit_lots(integer) from public, anon, authenticated;
revoke all on function public.refund_studio_credit_reservation(uuid,uuid,text,text) from public, anon, authenticated;
grant execute on function public.expire_studio_credit_lots(integer) to service_role;
grant execute on function public.refund_studio_credit_reservation(uuid,uuid,text,text) to service_role;
