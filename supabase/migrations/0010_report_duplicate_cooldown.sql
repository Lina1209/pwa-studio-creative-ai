-- Prevent repeated identical reports from one account during a cooldown window.
create table if not exists public.report_duplicate_events (
  id bigint generated always as identity primary key,
  reporter_user_id uuid not null references auth.users(id) on delete cascade,
  reported_user_id uuid not null references auth.users(id) on delete cascade,
  report_fingerprint text not null,
  created_at timestamptz not null default now()
);

create index if not exists report_duplicate_events_lookup_idx
  on public.report_duplicate_events(reporter_user_id, reported_user_id, report_fingerprint, created_at desc);

alter table public.report_duplicate_events enable row level security;
revoke all on public.report_duplicate_events from public, anon, authenticated;
grant all on public.report_duplicate_events to service_role;

create or replace function public.consume_report_duplicate_guard(
  p_reporter_user_id uuid,
  p_reported_user_id uuid,
  p_category text,
  p_content_reference text,
  p_cooldown_seconds integer default 86400
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_now timestamptz := clock_timestamp();
  v_fingerprint text;
  v_last timestamptz;
  v_retry integer;
begin
  if p_reporter_user_id is null or p_reported_user_id is null
     or p_reporter_user_id = p_reported_user_id
     or length(trim(coalesce(p_category, ''))) = 0
     or p_cooldown_seconds < 60 or p_cooldown_seconds > 604800
     or length(coalesce(p_content_reference, '')) > 1000 then
    raise exception 'Invalid report duplicate guard parameters' using errcode = '22023';
  end if;

  v_fingerprint := md5(lower(trim(p_category)) || ':' || lower(trim(coalesce(p_content_reference, ''))));

  perform pg_advisory_xact_lock(hashtextextended(
    p_reporter_user_id::text || ':' || p_reported_user_id::text || ':' || v_fingerprint, 0
  ));

  delete from public.report_duplicate_events
   where created_at <= v_now - interval '7 days';

  select max(created_at) into v_last
    from public.report_duplicate_events
   where reporter_user_id = p_reporter_user_id
     and reported_user_id = p_reported_user_id
     and report_fingerprint = v_fingerprint
     and created_at > v_now - make_interval(secs => p_cooldown_seconds);

  if v_last is not null then
    v_retry := greatest(1, ceil(extract(epoch from (
      v_last + make_interval(secs => p_cooldown_seconds) - v_now
    )))::integer);
    return jsonb_build_object('allowed', false, 'retry_after_seconds', v_retry);
  end if;

  insert into public.report_duplicate_events(
    reporter_user_id, reported_user_id, report_fingerprint, created_at
  ) values (p_reporter_user_id, p_reported_user_id, v_fingerprint, v_now);

  return jsonb_build_object('allowed', true, 'retry_after_seconds', 0);
end;
$$;

revoke all on function public.consume_report_duplicate_guard(uuid, uuid, text, text, integer)
  from public, anon, authenticated;
grant execute on function public.consume_report_duplicate_guard(uuid, uuid, text, text, integer)
  to service_role;

comment on table public.report_duplicate_events is
  'Server-only cooldown ledger preventing the same reporter from repeatedly submitting an identical report.';
