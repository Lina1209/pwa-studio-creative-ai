-- Atomic, cross-instance rate limits for community abuse controls.
-- The function owns its policy; callers cannot choose their own limits.

create table if not exists public.community_rate_limits (
  user_id uuid not null references auth.users(id) on delete cascade,
  action text not null check (action in ('report_submission', 'direct_message')),
  window_started_at timestamptz not null,
  hit_count integer not null check (hit_count > 0),
  updated_at timestamptz not null default now(),
  primary key (user_id, action)
);

alter table public.community_rate_limits enable row level security;
revoke all on public.community_rate_limits from anon, authenticated;
revoke all on public.community_rate_limits from service_role;
grant select, insert, update, delete on public.community_rate_limits to service_role;

create or replace function public.consume_community_rate_limit(
  p_user_id uuid,
  p_action text
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_limit integer;
  v_window_seconds integer;
  v_window_start timestamptz;
  v_count integer;
begin
  if p_user_id is null then
    raise exception 'user id is required';
  end if;

  if p_action = 'report_submission' then
    v_limit := 5;
    v_window_seconds := 86400;
  elsif p_action = 'direct_message' then
    v_limit := 20;
    v_window_seconds := 60;
  else
    raise exception 'unsupported rate limit action';
  end if;

  v_window_start := to_timestamp(
    floor(extract(epoch from now()) / v_window_seconds) * v_window_seconds
  );

  insert into public.community_rate_limits
    (user_id, action, window_started_at, hit_count, updated_at)
  values
    (p_user_id, p_action, v_window_start, 1, now())
  on conflict (user_id, action) do update
    set window_started_at = excluded.window_started_at,
        hit_count = case
          when public.community_rate_limits.window_started_at = excluded.window_started_at
            then public.community_rate_limits.hit_count + 1
          else 1
        end,
        updated_at = now()
    where public.community_rate_limits.window_started_at <> excluded.window_started_at
       or public.community_rate_limits.hit_count < v_limit
  returning hit_count into v_count;

  return found;
end;
$$;

revoke all on function public.consume_community_rate_limit(uuid, text) from public, anon, authenticated;
grant execute on function public.consume_community_rate_limit(uuid, text) to service_role;

comment on function public.consume_community_rate_limit(uuid, text) is
  'Atomic server-only fixed-window limiter: 5 reports/day and 20 direct messages/minute per user.';
