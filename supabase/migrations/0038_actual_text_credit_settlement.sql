-- Settle token-based text reservations at actual provider token cost.
-- The reserved ceiling is split into actual spend plus an auditable release.
-- This function is service-role-only and keeps the original reservation immutable
-- once finalized; exact retries are idempotent.
alter table public.credit_reservations
  add column if not exists settled_credits bigint
  check (settled_credits is null or (settled_credits >= 0 and settled_credits <= amount_credits));

create or replace function public.settle_studio_credit_reservation_actual(
  p_quote_id uuid,
  p_actual_credits bigint,
  p_reason text default null
) returns setof public.credit_reservations
language plpgsql security definer set search_path='' as $$
declare
  v_res public.credit_reservations%rowtype;
  v_alloc record;
  v_consume bigint;
  v_remaining bigint;
  v_released bigint;
begin
  if p_quote_id is null or p_actual_credits is null or p_actual_credits < 0
     or p_reason is null or length(p_reason) > 200 then
    raise exception 'invalid_actual_credit_settlement';
  end if;

  select * into v_res
    from public.credit_reservations
   where quote_id=p_quote_id
   for update;
  if not found then raise exception 'credit_reservation_not_found'; end if;

  if v_res.operation_type <> 'text_generation' then
    raise exception 'credit_reservation_operation_mismatch';
  end if;

  if v_res.status='settled' then
    if v_res.settled_credits is not distinct from p_actual_credits then
      return next v_res; return;
    end if;
    raise exception 'credit_actual_settlement_conflict';
  end if;
  if v_res.status <> 'reserved' then
    raise exception 'credit_reservation_already_finalized';
  end if;
  if p_actual_credits > v_res.amount_credits then
    raise exception 'actual_credit_cost_exceeds_reservation';
  end if;

  v_remaining := p_actual_credits;
  for v_alloc in
    select a.lot_id,a.credits
      from public.credit_reservation_allocations a
      join public.credit_lots l on l.id=a.lot_id
     where a.reservation_id=v_res.id
     order by l.expires_at asc nulls last, l.created_at asc, l.id asc
  loop
    v_consume := least(v_remaining,v_alloc.credits);
    update public.credit_lots
       set reserved_credits=reserved_credits-v_alloc.credits,
           remaining_credits=remaining_credits-v_consume
     where id=v_alloc.lot_id
       and reserved_credits >= v_alloc.credits
       and remaining_credits >= v_consume;
    if not found then raise exception 'credit_lot_allocation_inconsistent'; end if;
    v_remaining := v_remaining-v_consume;
  end loop;
  if v_remaining <> 0 then raise exception 'credit_reservation_allocation_incomplete'; end if;

  v_released := v_res.amount_credits-p_actual_credits;
  update public.credit_reservations
     set status='settled', settled_credits=p_actual_credits, finalized_at=pg_catalog.now()
   where id=v_res.id
   returning * into v_res;

  if p_actual_credits > 0 then
    insert into public.credit_ledger(user_id,reservation_id,entry_type,amount_credits,
      idempotency_key,description,metadata)
    values(v_res.user_id,v_res.id,'spend',-p_actual_credits,
      'spend:'||v_res.id::text,'Списание за текстовый AI-запрос',
      pg_catalog.jsonb_build_object('reason',p_reason,'settled_credits',p_actual_credits));
  end if;
  if v_released > 0 then
    insert into public.credit_ledger(user_id,reservation_id,entry_type,amount_credits,
      idempotency_key,description,metadata)
    values(v_res.user_id,v_res.id,'release',v_released,
      'partial-release:'||v_res.id::text,'Возврат неиспользованного резерва',
      pg_catalog.jsonb_build_object('reason',p_reason,'released_credits',v_released));
  end if;

  return next v_res;
end; $$;

revoke all on function public.settle_studio_credit_reservation_actual(uuid,bigint,text)
  from public,anon,authenticated;
grant execute on function public.settle_studio_credit_reservation_actual(uuid,bigint,text)
  to service_role;
