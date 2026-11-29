-- Atomic per-account throttles for public community actions.
create table if not exists public.community_rate_events (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  action_key text not null,
  created_at timestamptz not null default now(),
  constraint community_rate_events_action_check
    check (action_key in ('profile_search', 'profile_view', 'report_create', 'block_action'))
);

create index if not exists community_rate_events_lookup_idx
  on public.community_rate_events(user_id, action_key, created_at desc);

alter table public.community_rate_events enable row level security;
revoke all on public.community_rate_events from public, anon, authenticated;
grant all on public.community_rate_events to service_role;

create or replace function public.consume_community_rate_limit(
  p_user_id uuid,
  p_action_key text,
  p_window_seconds integer,
  p_max_events integer
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_now timestamptz := clock_timestamp();
  v_count bigint;
  v_oldest timestamptz;
  v_retry integer;
begin
  if p_user_id is null
     or p_action_key not in ('profile_search', 'profile_view', 'report_create', 'block_action')
     or p_window_seconds < 1 or p_window_seconds > 86400
     or p_max_events < 1 or p_max_events > 100 then
    raise exception 'Invalid community rate-limit parameters'
      using errcode = '22023';
  end if;

  perform pg_advisory_xact_lock(
    hashtextextended(p_user_id::text || ':' || p_action_key, 0)
  );

  delete from public.community_rate_events
   where user_id = p_user_id
     and action_key = p_action_key
     and created_at <= v_now - make_interval(secs => p_window_seconds);

  select count(*), min(created_at)
    into v_count, v_oldest
    from public.community_rate_events
   where user_id = p_user_id
     and action_key = p_action_key
     and created_at > v_now - make_interval(secs => p_window_seconds);

  if v_count >= p_max_events then
    v_retry := greatest(1, ceil(extract(epoch from (
      v_oldest + make_interval(secs => p_window_seconds) - v_now
    )))::integer);
    return jsonb_build_object(
      'allowed', false,
      'reason', 'rate_limited',
      'retry_after_seconds', v_retry
    );
  end if;

  insert into public.community_rate_events(user_id, action_key, created_at)
  values (p_user_id, p_action_key, v_now);

  return jsonb_build_object(
    'allowed', true,
    'remaining', greatest(0, p_max_events - v_count - 1),
    'retry_after_seconds', 0
  );
end;
$$;

revoke all on function public.consume_community_rate_limit(uuid, text, integer, integer)
  from public, anon, authenticated;
grant execute on function public.consume_community_rate_limit(uuid, text, integer, integer)
  to service_role;

comment on table public.community_rate_events is
  'Server-only event ledger for atomic rate limits on community search, profile views, reports and blocks.';
