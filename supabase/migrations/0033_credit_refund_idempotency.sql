-- Refund idempotency must match every financially/audit relevant input.
-- Reusing the same reservation and key with a different actor or reason is a conflict.

create or replace function public.refund_studio_credit_reservation(
  p_quote_id uuid, p_actor_user_id uuid, p_reason text, p_idempotency_key text
) returns setof public.credit_refunds
language plpgsql security invoker set search_path='' as $$
declare
  v_res public.credit_reservations%rowtype;
  v_ref public.credit_refunds%rowtype;
  v_lot public.credit_lots%rowtype;
  v_existing public.credit_refunds%rowtype;
  v_reason text;
begin
  v_reason := btrim(coalesce(p_reason, ''));
  if p_quote_id is null or p_actor_user_id is null
     or length(v_reason) < 3 or length(p_reason) > 500
     or p_idempotency_key is null or length(p_idempotency_key) < 8
     or length(p_idempotency_key) > 200
  then raise exception 'invalid_credit_refund'; end if;

  select * into v_res from public.credit_reservations
    where quote_id = p_quote_id for update;
  if not found then raise exception 'credit_reservation_not_found'; end if;

  -- Serialize uses of a key even when callers name different reservations.
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended('credit-refund:' || p_idempotency_key, 32)
  );

  select * into v_existing from public.credit_refunds
    where reservation_id = v_res.id or idempotency_key = p_idempotency_key limit 1;
  if found then
    if v_existing.reservation_id <> v_res.id
       or v_existing.idempotency_key <> p_idempotency_key
       or v_existing.actor_user_id <> p_actor_user_id
       or v_existing.reason <> v_reason then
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
    jsonb_build_object('reason', v_reason, 'actor_user_id', p_actor_user_id));

  insert into public.credit_refunds(reservation_id, user_id, refund_lot_id,
    credits, actor_user_id, reason, idempotency_key)
  values(v_res.id, v_res.user_id, v_lot.id, v_res.amount_credits,
    p_actor_user_id, v_reason, p_idempotency_key)
  returning * into v_ref;
  return next v_ref;
end; $$;
