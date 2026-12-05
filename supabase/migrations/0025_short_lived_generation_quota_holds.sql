-- Quota reservations are short-lived admission holds, not 24-hour quota entries.
-- The rolling quota window is still used for counting generation_jobs; a hold only
-- needs to survive the job INSERT request and its immediate attachment attempt.
create or replace function public.reserve_generation_quota(
  p_owner_id uuid,
  p_kind text,
  p_limit integer,
  p_window_seconds integer
) returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_now timestamptz := clock_timestamp();
  v_count bigint;
  v_reservation_id uuid;
begin
  if p_owner_id is null or p_kind is null
     or p_kind not in ('image','video','speech','music')
     or p_limit < 1 or p_window_seconds < 1 then
    raise exception 'invalid quota reservation arguments' using errcode = '22023';
  end if;

  perform pg_advisory_xact_lock(hashtextextended(p_owner_id::text || ':' || p_kind, 0));

  delete from public.generation_quota_reservations
   where owner_id = p_owner_id and kind = p_kind and expires_at <= v_now;

  select
    (select count(*) from public.generation_jobs
      where owner_id = p_owner_id and kind = p_kind
        and created_at >= v_now - make_interval(secs => p_window_seconds))
    +
    (select count(*) from public.generation_quota_reservations
      where owner_id = p_owner_id and kind = p_kind
        and expires_at > v_now and job_id is null)
  into v_count;

  if v_count >= p_limit then
    return jsonb_build_object('allowed', false, 'reservation_id', null);
  end if;

  insert into public.generation_quota_reservations(owner_id, kind, expires_at)
    values (p_owner_id, p_kind, v_now + interval '5 minutes')
    returning id into v_reservation_id;

  return jsonb_build_object('allowed', true, 'reservation_id', v_reservation_id);
end;
$$;

revoke all on function public.reserve_generation_quota(uuid,text,integer,integer)
  from public, anon, authenticated;
grant execute on function public.reserve_generation_quota(uuid,text,integer,integer)
  to service_role;
