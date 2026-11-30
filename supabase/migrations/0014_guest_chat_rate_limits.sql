-- PWA Studio: persistent, atomic rate limits for anonymous Kati chat.
-- Apply this migration in the connected Supabase SQL Editor before enabling guest chat.

create table if not exists public.guest_chat_rate_limits (
  user_id uuid primary key references auth.users(id) on delete cascade,
  window_started_at timestamptz not null default now(),
  request_count integer not null default 0 check (request_count >= 0)
);

alter table public.guest_chat_rate_limits enable row level security;
-- No direct table access is granted to browser roles. The backend reserves requests
-- through a narrowly scoped SECURITY DEFINER function using its server-only key.

create or replace function public.reserve_guest_chat_request(
  p_user_id uuid,
  p_max_requests integer default 10,
  p_window_seconds integer default 3600
)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_count integer;
  v_reset boolean;
begin
  if p_user_id is null or p_max_requests < 1 or p_window_seconds < 1 then
    raise exception 'Invalid guest quota parameters';
  end if;

  insert into public.guest_chat_rate_limits (user_id, window_started_at, request_count)
  values (p_user_id, now(), 1)
  on conflict (user_id) do update
    set window_started_at = case
          when public.guest_chat_rate_limits.window_started_at <= now() - make_interval(secs => p_window_seconds)
          then now()
          else public.guest_chat_rate_limits.window_started_at
        end,
        request_count = case
          when public.guest_chat_rate_limits.window_started_at <= now() - make_interval(secs => p_window_seconds)
          then 1
          else public.guest_chat_rate_limits.request_count + 1
        end
  returning request_count into v_count;

  return v_count <= p_max_requests;
end;
$$;

revoke all on public.guest_chat_rate_limits from public, anon, authenticated;
revoke all on function public.reserve_guest_chat_request(uuid, integer, integer) from public, anon, authenticated;
grant execute on function public.reserve_guest_chat_request(uuid, integer, integer) to service_role;
