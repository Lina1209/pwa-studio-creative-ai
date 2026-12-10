-- Tighten idempotency equivalence for credit grants and reservations.
-- Reusing an operation key is allowed only when every financially relevant input matches.

create or replace function public.grant_studio_credits(
  p_user_id uuid, p_lot_type text, p_credits bigint, p_expires_at timestamptz,
  p_source_ref text, p_actor_user_id uuid, p_idempotency_key text
) returns setof public.credit_lots
language plpgsql security invoker set search_path='' as $$
declare v_lot public.credit_lots%rowtype; v_ledger_key text;
begin
  if p_user_id is null or p_actor_user_id is null or p_credits is null or p_credits <= 0
     or p_source_ref is null or length(p_source_ref) < 8
     or p_idempotency_key is null or length(p_idempotency_key) < 8
     or p_lot_type not in ('free_monthly','subscription','purchased','bonus','admin_adjustment')
     or (p_lot_type in ('free_monthly','subscription','bonus') and p_expires_at is null)
  then raise exception 'invalid_credit_grant'; end if;

  v_ledger_key := 'grant:' || p_idempotency_key;
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended(p_user_id::text || ':' || p_source_ref, 30)
  );

  select l.* into v_lot from public.credit_lots l
    where l.source_ref=p_source_ref and l.user_id=p_user_id limit 1;
  if found then
    if v_lot.granted_credits <> p_credits
       or v_lot.lot_type <> p_lot_type
       or v_lot.expires_at is distinct from p_expires_at
       or v_lot.created_by is distinct from p_actor_user_id
       or not exists (
         select 1 from public.credit_ledger e
         where e.lot_id=v_lot.id and e.entry_type='grant'
           and e.idempotency_key=v_ledger_key and e.amount_credits=p_credits
       )
    then raise exception 'credit_grant_conflict'; end if;
    return next v_lot; return;
  end if;

  if exists (select 1 from public.credit_ledger e where e.idempotency_key=v_ledger_key) then
    raise exception 'credit_grant_conflict';
  end if;

  insert into public.credit_lots(user_id,lot_type,granted_credits,remaining_credits,
    expires_at,source_ref,created_by)
  values(p_user_id,p_lot_type,p_credits,p_credits,p_expires_at,p_source_ref,p_actor_user_id)
  returning * into v_lot;

  insert into public.credit_ledger(user_id,lot_id,entry_type,amount_credits,
    idempotency_key,description,metadata)
  values(p_user_id,v_lot.id,'grant',p_credits,v_ledger_key,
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
    if v_existing.user_id <> p_user_id
       or v_existing.quote_id <> p_quote_id
       or v_existing.idempotency_key <> p_idempotency_key
       or v_existing.amount_credits <> p_amount_credits
       or v_existing.price_version <> p_price_version
       or v_existing.operation_type <> p_operation_type
       or v_existing.operation_snapshot is distinct from p_operation_snapshot
    then raise exception 'credit_reservation_conflict'; end if;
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
