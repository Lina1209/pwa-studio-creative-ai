-- A persisted generation job is a second replay barrier if attaching its
-- quote-claim row failed after job creation. Never reclaim that quote later.
create or replace function public.claim_generation_quote(
  p_owner_id uuid,
  p_kind text,
  p_quote_id text,
  p_ttl_seconds integer default 900
) returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
declare
  v_id uuid;
begin
  if p_owner_id is null or p_kind is null or p_kind not in ('image','video','speech','music')
     or p_quote_id is null or length(p_quote_id) <> 64
     or p_ttl_seconds < 60 or p_ttl_seconds > 3600 then
    raise exception 'invalid quote claim arguments' using errcode = '22023';
  end if;

  perform pg_advisory_xact_lock(hashtextextended(p_owner_id::text || ':' || p_kind || ':' || p_quote_id, 0));

  -- The claim may have expired while the job persisted but claim attachment
  -- failed. The job's immutable owner/kind/quote tuple must still block replay.
  if exists (
    select 1
      from public.generation_jobs j
     where j.owner_id = p_owner_id
       and j.kind = p_kind
       and j.settings->>'quote_id' = p_quote_id
  ) then
    return jsonb_build_object('allowed', false, 'claim_id', null);
  end if;

  insert into public.generation_quote_claims(owner_id, kind, quote_id, expires_at)
    values (p_owner_id, p_kind, p_quote_id, clock_timestamp() + make_interval(secs => p_ttl_seconds))
  on conflict (owner_id, kind, quote_id) do update
    set id = gen_random_uuid(),
        claimed_at = clock_timestamp(),
        expires_at = clock_timestamp() + make_interval(secs => p_ttl_seconds)
    where generation_quote_claims.job_id is null
      and generation_quote_claims.expires_at <= clock_timestamp()
  returning id into v_id;

  return jsonb_build_object('allowed', v_id is not null, 'claim_id', v_id);
end;
$$;

revoke all on function public.claim_generation_quote(uuid,text,text,integer)
  from public, anon, authenticated;
grant execute on function public.claim_generation_quote(uuid,text,text,integer)
  to service_role;
