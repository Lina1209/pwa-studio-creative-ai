-- Atomic per-user protection for explicitly requested Google Speech transcription.
-- Fixed windows are server-defined; callers cannot select or weaken the policy.
create table if not exists public.google_speech_rate_limits (
  user_id uuid primary key references auth.users(id) on delete cascade,
  window_started_at timestamptz not null,
  hit_count integer not null check (hit_count > 0),
  updated_at timestamptz not null default pg_catalog.now()
);
alter table public.google_speech_rate_limits enable row level security;
revoke all on public.google_speech_rate_limits from public, anon, authenticated, service_role;
grant select, insert, update, delete on public.google_speech_rate_limits to service_role;

create or replace function public.consume_google_speech_rate_limit(p_user_id uuid)
returns boolean
language plpgsql security definer set search_path=''
as $function$
declare
  v_window_start timestamptz;
  v_count integer;
begin
  if p_user_id is null then raise exception 'user_id_required'; end if;
  -- Maximum 10 requests per rolling fixed 5-minute bucket per account.
  v_window_start := pg_catalog.to_timestamp(
    pg_catalog.floor(pg_catalog.extract(epoch from pg_catalog.now()) / 300) * 300
  );
  insert into public.google_speech_rate_limits(user_id,window_started_at,hit_count,updated_at)
  values(p_user_id,v_window_start,1,pg_catalog.now())
  on conflict(user_id) do update
    set window_started_at=excluded.window_started_at,
        hit_count=case
          when public.google_speech_rate_limits.window_started_at=excluded.window_started_at
          then public.google_speech_rate_limits.hit_count+1 else 1 end,
        updated_at=pg_catalog.now()
    where public.google_speech_rate_limits.window_started_at<>excluded.window_started_at
       or public.google_speech_rate_limits.hit_count<10
  returning hit_count into v_count;
  return found;
end;
$function$;
revoke all on function public.consume_google_speech_rate_limit(uuid) from public,anon,authenticated;
grant execute on function public.consume_google_speech_rate_limit(uuid) to service_role;
comment on function public.consume_google_speech_rate_limit(uuid) is
  'Atomic server-only limit: at most 10 Google Speech requests per account per fixed 5-minute window.';
