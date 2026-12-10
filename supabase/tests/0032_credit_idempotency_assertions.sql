-- Behavioral assertions for migration 0032 idempotency equivalence.
do $$
declare
  v_user uuid := '92000000-0000-0000-0000-000000000001';
  v_actor uuid := '92000000-0000-0000-0000-000000000002';
  v_other_actor uuid := '92000000-0000-0000-0000-000000000003';
  v_quote uuid := '92000000-0000-0000-0000-000000000004';
  v_idem uuid := '92000000-0000-0000-0000-000000000005';
  v_expiry timestamptz := pg_catalog.now() + interval '30 days';
  v_count integer;
begin
  insert into auth.users(id) values (v_user), (v_actor), (v_other_actor)
  on conflict (id) do nothing;

  perform * from public.grant_studio_credits(
    v_user, 'bonus', 100, v_expiry, 'ci-idem-grant-001', v_actor,
    'ci-idem-grant-key-001'
  );
  -- An exact retry is safe and returns the original lot.
  perform * from public.grant_studio_credits(
    v_user, 'bonus', 100, v_expiry, 'ci-idem-grant-001', v_actor,
    'ci-idem-grant-key-001'
  );

  begin
    perform * from public.grant_studio_credits(
      v_user, 'bonus', 100, v_expiry + interval '1 day',
      'ci-idem-grant-001', v_actor, 'ci-idem-grant-key-001'
    );
    raise exception 'test_expected_grant_expiry_conflict';
  exception when others then
    if sqlerrm <> 'credit_grant_conflict' then raise; end if;
  end;

  begin
    perform * from public.grant_studio_credits(
      v_user, 'bonus', 100, v_expiry,
      'ci-idem-grant-001', v_other_actor, 'ci-idem-grant-key-001'
    );
    raise exception 'test_expected_grant_actor_conflict';
  exception when others then
    if sqlerrm <> 'credit_grant_conflict' then raise; end if;
  end;

  begin
    perform * from public.grant_studio_credits(
      v_user, 'bonus', 100, v_expiry,
      'ci-idem-grant-001', v_actor, 'ci-idem-grant-key-002'
    );
    raise exception 'test_expected_grant_key_conflict';
  exception when others then
    if sqlerrm <> 'credit_grant_conflict' then raise; end if;
  end;

  perform * from public.reserve_studio_credits(
    v_user, v_quote, v_idem, 25, 'price-v1', 'image',
    '{"model":"image-model","quality":"standard"}'::jsonb
  );
  -- Exact retry returns the existing reservation without taking credits twice.
  perform * from public.reserve_studio_credits(
    v_user, v_quote, v_idem, 25, 'price-v1', 'image',
    '{"model":"image-model","quality":"standard"}'::jsonb
  );

  begin
    perform * from public.reserve_studio_credits(
      v_user, v_quote, v_idem, 25, 'price-v2', 'image',
      '{"model":"image-model","quality":"standard"}'::jsonb
    );
    raise exception 'test_expected_price_version_conflict';
  exception when others then
    if sqlerrm <> 'credit_reservation_conflict' then raise; end if;
  end;

  begin
    perform * from public.reserve_studio_credits(
      v_user, v_quote, v_idem, 25, 'price-v1', 'video',
      '{"model":"image-model","quality":"standard"}'::jsonb
    );
    raise exception 'test_expected_operation_type_conflict';
  exception when others then
    if sqlerrm <> 'credit_reservation_conflict' then raise; end if;
  end;

  begin
    perform * from public.reserve_studio_credits(
      v_user, v_quote, v_idem, 25, 'price-v1', 'image',
      '{"model":"image-model","quality":"high"}'::jsonb
    );
    raise exception 'test_expected_snapshot_conflict';
  exception when others then
    if sqlerrm <> 'credit_reservation_conflict' then raise; end if;
  end;

  select count(*) into v_count from public.credit_reservations
    where quote_id=v_quote;
  if v_count <> 1 then raise exception 'reservation_retry_created_duplicate'; end if;

  select count(*) into v_count from public.credit_ledger
    where user_id=v_user and entry_type='grant'
      and idempotency_key='grant:ci-idem-grant-key-001';
  if v_count <> 1 then raise exception 'grant_retry_created_duplicate_ledger'; end if;
end $$;
