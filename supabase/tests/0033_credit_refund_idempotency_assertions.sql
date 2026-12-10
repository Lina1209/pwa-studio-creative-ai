-- Behavioral assertions for strict refund idempotency.
do $$
declare
  v_user uuid := '93000000-0000-0000-0000-000000000001';
  v_actor uuid := '93000000-0000-0000-0000-000000000002';
  v_other_actor uuid := '93000000-0000-0000-0000-000000000003';
  v_quote uuid := '93000000-0000-0000-0000-000000000004';
  v_reservation uuid := '93000000-0000-0000-0000-000000000005';
  v_refund_count integer;
  v_other_quote uuid := '93000000-0000-0000-0000-000000000007';
begin
  insert into auth.users(id) values (v_user), (v_actor), (v_other_actor)
  on conflict (id) do nothing;

  insert into public.credit_reservations(
    id,user_id,quote_id,idempotency_key,amount_credits,price_version,
    operation_type,operation_snapshot,status,finalized_at
  ) values (
    v_reservation,v_user,v_quote,
    '93000000-0000-0000-0000-000000000006',17,'ci-price-v1',
    'image','{"model":"ci-test"}'::jsonb,'settled',pg_catalog.now()
  );

  perform * from public.refund_studio_credit_reservation(
    v_quote,v_actor,'Provider failed','ci-refund-idem-001'
  );
  -- Exact retry is idempotent.
  perform * from public.refund_studio_credit_reservation(
    v_quote,v_actor,'Provider failed','ci-refund-idem-001'
  );

  begin
    perform * from public.refund_studio_credit_reservation(
      v_quote,v_other_actor,'Provider failed','ci-refund-idem-001'
    );
    raise exception 'test_expected_refund_actor_conflict';
  exception when others then
    if sqlerrm <> 'credit_refund_conflict' then raise; end if;
  end;

  begin
    perform * from public.refund_studio_credit_reservation(
      v_quote,v_actor,'Different reason','ci-refund-idem-001'
    );
    raise exception 'test_expected_refund_reason_conflict';
  exception when others then
    if sqlerrm <> 'credit_refund_conflict' then raise; end if;
  end;


  insert into public.credit_reservations(
    user_id,quote_id,idempotency_key,amount_credits,price_version,
    operation_type,operation_snapshot,status,finalized_at
  ) values (
    v_user,v_other_quote,'93000000-0000-0000-0000-000000000008',9,'ci-price-v1',
    'image','{"model":"ci-test-other"}'::jsonb,'settled',pg_catalog.now()
  );

  begin
    perform * from public.refund_studio_credit_reservation(
      v_other_quote,v_actor,'Provider failed','ci-refund-idem-001'
    );
    raise exception 'test_expected_refund_key_reuse_conflict';
  exception when others then
    if sqlerrm <> 'credit_refund_conflict' then raise; end if;
  end;

  select count(*) into v_refund_count from public.credit_refunds
    where reservation_id=v_reservation;
  if v_refund_count <> 1 then
    raise exception 'refund_retry_created_duplicate_refund';
  end if;

  select count(*) into v_refund_count from public.credit_ledger
    where reservation_id=v_reservation and entry_type='refund';
  if v_refund_count <> 1 then
    raise exception 'refund_retry_created_duplicate_ledger';
  end if;
end $$;
