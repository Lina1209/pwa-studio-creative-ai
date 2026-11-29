-- Durable, atomic per-user limits for Kati Realtime session creation.
-- No client-facing table access: only the server-side service_role may execute the RPC.

create table if not exists public.kati_realtime_voice_usage (
    user_id uuid primary key references auth.users(id) on delete cascade,
    hour_bucket timestamptz not null,
    hourly_sessions integer not null default 0 check (hourly_sessions >= 0),
    day_bucket date not null,
    daily_sessions integer not null default 0 check (daily_sessions >= 0),
    updated_at timestamptz not null default now()
);

alter table public.kati_realtime_voice_usage enable row level security;

create or replace function public.consume_kati_realtime_session(
    p_user_id uuid,
    p_hourly_limit integer default 3,
    p_daily_limit integer default 10
)
returns boolean
language plpgsql
security definer
set search_path = public
as $$
declare
    v_hour_bucket timestamptz := date_trunc('hour', timezone('UTC', now())) at time zone 'UTC';
    v_day_bucket date := (timezone('UTC', now()))::date;
    v_hourly_sessions integer;
    v_daily_sessions integer;
    v_stored_hour timestamptz;
    v_stored_day date;
begin
    if p_user_id is null or p_hourly_limit < 1 or p_daily_limit < 1 then
        raise exception 'Invalid Kati voice quota arguments';
    end if;

    insert into public.kati_realtime_voice_usage (
        user_id, hour_bucket, hourly_sessions, day_bucket, daily_sessions
    ) values (
        p_user_id, v_hour_bucket, 0, v_day_bucket, 0
    ) on conflict (user_id) do nothing;

    select hour_bucket, hourly_sessions, day_bucket, daily_sessions
      into v_stored_hour, v_hourly_sessions, v_stored_day, v_daily_sessions
      from public.kati_realtime_voice_usage
     where user_id = p_user_id
     for update;

    if v_stored_hour <> v_hour_bucket then
        v_hourly_sessions := 0;
    end if;
    if v_stored_day <> v_day_bucket then
        v_daily_sessions := 0;
    end if;

    if v_hourly_sessions >= p_hourly_limit or v_daily_sessions >= p_daily_limit then
        return false;
    end if;

    update public.kati_realtime_voice_usage
       set hour_bucket = v_hour_bucket,
           hourly_sessions = v_hourly_sessions + 1,
           day_bucket = v_day_bucket,
           daily_sessions = v_daily_sessions + 1,
           updated_at = now()
     where user_id = p_user_id;

    return true;
end;
$$;

revoke all on table public.kati_realtime_voice_usage from public, anon, authenticated;
revoke all on function public.consume_kati_realtime_session(uuid, integer, integer) from public, anon, authenticated;
grant execute on function public.consume_kati_realtime_session(uuid, integer, integer) to service_role;
