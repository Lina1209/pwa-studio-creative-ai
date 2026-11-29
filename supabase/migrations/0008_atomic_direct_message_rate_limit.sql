-- Atomic rolling-window rate limit for direct messages.
-- Each accepted attempt is recorded before the message insert; failed inserts
-- consume a slot conservatively rather than allowing a concurrent burst bypass.

create table if not exists public.direct_message_rate_events (
  id bigint generated always as identity primary key,
  sender_id uuid not null references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);

create index if not exists direct_message_rate_events_sender_created_idx
  on public.direct_message_rate_events(sender_id, created_at desc);

alter table public.direct_message_rate_events enable row level security;
revoke all on public.direct_message_rate_events from public, anon, authenticated;
grant all on public.direct_message_rate_events to service_role;

create or replace function public.consume_direct_message_rate_limit(
  p_sender_id uuid,
  p_window_seconds integer default 60,
  p_max_messages integer default 20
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
  if p_sender_id is null
     or p_window_seconds < 1 or p_window_seconds > 3600
     or p_max_messages < 1 or p_max_messages > 100 then
    raise exception 'Invalid direct-message rate-limit parameters'
      using errcode = '22023';
  end if;

  -- Serialize requests from the same sender; other users remain independent.
  perform pg_advisory_xact_lock(hashtextextended(p_sender_id::text, 0));

  delete from public.direct_message_rate_events
   where sender_id = p_sender_id
     and created_at <= v_now - make_interval(secs => p_window_seconds);

  select count(*), min(created_at)
    into v_count, v_oldest
    from public.direct_message_rate_events
   where sender_id = p_sender_id
     and created_at > v_now - make_interval(secs => p_window_seconds);

  if v_count >= p_max_messages then
    v_retry := greatest(
      1,
      ceil(extract(epoch from (
        v_oldest + make_interval(secs => p_window_seconds) - v_now
      )))::integer
    );
    return jsonb_build_object(
      'allowed', false,
      'reason', 'rate_limited',
      'retry_after_seconds', v_retry
    );
  end if;

  insert into public.direct_message_rate_events(sender_id, created_at)
  values (p_sender_id, v_now);

  return jsonb_build_object(
    'allowed', true,
    'remaining', greatest(0, p_max_messages - v_count - 1),
    'retry_after_seconds', 0
  );
end;
$$;

revoke all on function public.consume_direct_message_rate_limit(uuid, integer, integer)
  from public, anon, authenticated;
grant execute on function public.consume_direct_message_rate_limit(uuid, integer, integer)
  to service_role;

comment on table public.direct_message_rate_events is
  'Server-only event ledger for atomic per-sender direct-message throttling.';
