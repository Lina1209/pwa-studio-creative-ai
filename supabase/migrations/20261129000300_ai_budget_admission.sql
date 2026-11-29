-- PWA Studio: atomic AI spend admission and request reservations.
-- Review against the live Supabase schema and apply BEFORE deploying code that
-- enables AI_BUDGET_ENFORCEMENT_ENABLED. No client role may call these RPCs.

create table if not exists public.ai_budget_reservations (
  request_id uuid primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  endpoint text not null check (endpoint in ('chat', 'prompts')),
  reserved_usd numeric(12, 6) not null check (reserved_usd > 0),
  actual_usd numeric(12, 6),
  status text not null default 'reserved'
    check (status in ('reserved', 'settled', 'released')),
  created_at timestamptz not null default now(),
  settled_at timestamptz,
  check (actual_usd is null or actual_usd >= 0)
);

create index if not exists ai_budget_reservations_user_created_idx
  on public.ai_budget_reservations(user_id, created_at desc);
create index if not exists ai_budget_reservations_active_idx
  on public.ai_budget_reservations(user_id, created_at)
  where status = 'reserved';

alter table public.ai_budget_reservations enable row level security;
revoke all on public.ai_budget_reservations from anon, authenticated;
grant select, insert, update on public.ai_budget_reservations to service_role;

create or replace function public.reserve_ai_budget(
  p_request_id uuid,
  p_user_id uuid,
  p_endpoint text,
  p_reserved_usd numeric,
  p_user_daily_limit_usd numeric,
  p_global_daily_limit_usd numeric,
  p_max_inflight_per_user integer
) returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_existing public.ai_budget_reservations%rowtype;
  v_user_spend numeric(14, 6);
  v_global_spend numeric(14, 6);
  v_inflight integer;
  v_day_start timestamptz := date_trunc('day', now() at time zone 'UTC') at time zone 'UTC';
begin
  if p_request_id is null or p_user_id is null
     or p_endpoint is null or p_endpoint not in ('chat', 'prompts')
     or p_reserved_usd is null or p_reserved_usd <= 0
     or p_user_daily_limit_usd is null or p_user_daily_limit_usd <= 0
     or p_global_daily_limit_usd is null or p_global_daily_limit_usd <= 0
     or p_max_inflight_per_user is null or p_max_inflight_per_user < 1 then
    raise exception 'Invalid AI budget reservation parameters';
  end if;

  -- Serialize admission across the global budget and this user's concurrency.
  perform pg_advisory_xact_lock(hashtextextended('pwa_ai_budget_global', 0));
  perform pg_advisory_xact_lock(hashtextextended('pwa_ai_budget_user:' || p_user_id::text, 0));

  select * into v_existing
    from public.ai_budget_reservations
    where request_id = p_request_id;
  if found then
    if v_existing.user_id <> p_user_id or v_existing.endpoint <> p_endpoint then
      raise exception 'AI request ID collision';
    end if;
    return jsonb_build_object(
      'allowed', v_existing.status = 'reserved',
      'reason', case when v_existing.status = 'reserved' then 'already_reserved' else 'already_finalized' end,
      'reserved_usd', v_existing.reserved_usd
    );
  end if;

  select coalesce(sum(case when status = 'reserved' then reserved_usd else actual_usd end), 0)
    into v_user_spend
  from public.ai_budget_reservations
  where user_id = p_user_id and created_at >= v_day_start
    and status in ('reserved', 'settled');

  select count(*) into v_inflight
  from public.ai_budget_reservations
  where user_id = p_user_id and status = 'reserved';

  if v_inflight >= p_max_inflight_per_user then
    return jsonb_build_object('allowed', false, 'reason', 'too_many_inflight');
  end if;
  if v_user_spend + p_reserved_usd > p_user_daily_limit_usd then
    return jsonb_build_object('allowed', false, 'reason', 'user_daily_budget');
  end if;

  select coalesce(sum(case when status = 'reserved' then reserved_usd else actual_usd end), 0)
    into v_global_spend
  from public.ai_budget_reservations
  where created_at >= v_day_start and status in ('reserved', 'settled');

  if v_global_spend + p_reserved_usd > p_global_daily_limit_usd then
    return jsonb_build_object('allowed', false, 'reason', 'global_daily_budget');
  end if;

  insert into public.ai_budget_reservations(
    request_id, user_id, endpoint, reserved_usd, status
  ) values (p_request_id, p_user_id, p_endpoint, p_reserved_usd, 'reserved');

  return jsonb_build_object('allowed', true, 'reason', 'reserved', 'reserved_usd', p_reserved_usd);
end;
$$;

create or replace function public.settle_ai_budget(
  p_request_id uuid,
  p_actual_usd numeric
) returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  if p_request_id is null or p_actual_usd is null or p_actual_usd < 0 then
    raise exception 'Invalid AI budget settlement parameters';
  end if;

  update public.ai_budget_reservations
    set status = 'settled', actual_usd = p_actual_usd, settled_at = now()
    where request_id = p_request_id and status = 'reserved';
  return found;
end;
$$;

create or replace function public.release_ai_budget(
  p_request_id uuid
) returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  if p_request_id is null then
    raise exception 'Invalid AI budget release parameters';
  end if;

  update public.ai_budget_reservations
    set status = 'released', settled_at = now()
    where request_id = p_request_id and status = 'reserved';
  return found;
end;
$$;

revoke all on function public.reserve_ai_budget(uuid, uuid, text, numeric, numeric, numeric, integer) from public, anon, authenticated;
revoke all on function public.settle_ai_budget(uuid, numeric) from public, anon, authenticated;
revoke all on function public.release_ai_budget(uuid) from public, anon, authenticated;
grant execute on function public.reserve_ai_budget(uuid, uuid, text, numeric, numeric, numeric, integer) to service_role;
grant execute on function public.settle_ai_budget(uuid, numeric) to service_role;
grant execute on function public.release_ai_budget(uuid) to service_role;

comment on table public.ai_budget_reservations is
  'Server-only atomic AI budget reservations. Settled costs are authoritative only when supplied from trusted provider usage; unknown costs are conservatively settled at the reservation amount.';
