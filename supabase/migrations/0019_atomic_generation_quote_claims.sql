-- Atomic, owner-scoped quote consumption. Apply only in disposable/staging PostgreSQL first.
create table if not exists public.generation_quote_claims (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  kind text not null check (kind in ('image','video','speech','music')),
  quote_id text not null check (length(quote_id) = 64),
  job_id uuid references public.generation_jobs(id) on delete set null,
  claimed_at timestamptz not null default now(),
  expires_at timestamptz not null,
  unique(owner_id, kind, quote_id)
);
create index if not exists generation_quote_claims_expiry_idx
  on public.generation_quote_claims(expires_at) where job_id is null;
alter table public.generation_quote_claims enable row level security;
revoke all on public.generation_quote_claims from anon, authenticated;
grant all on public.generation_quote_claims to service_role;

create or replace function public.claim_generation_quote(
  p_owner_id uuid, p_kind text, p_quote_id text, p_ttl_seconds integer default 900
) returns jsonb
language plpgsql security definer
set search_path = pg_catalog, public
as $$
declare v_id uuid;
begin
  if p_owner_id is null or p_kind is null or p_kind not in ('image','video','speech','music')
     or p_quote_id is null or length(p_quote_id) <> 64
     or p_ttl_seconds < 60 or p_ttl_seconds > 3600 then
    raise exception 'invalid quote claim arguments' using errcode = '22023';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(p_owner_id::text || ':' || p_kind || ':' || p_quote_id, 0));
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

create or replace function public.attach_generation_quote_claim(p_claim_id uuid, p_job_id uuid)
returns boolean
language sql security definer
set search_path = pg_catalog, public
as $$
  update public.generation_quote_claims
     set job_id = p_job_id, expires_at = 'infinity'::timestamptz
   where id = p_claim_id and job_id is null
     and expires_at > clock_timestamp()
     and exists (
       select 1 from public.generation_jobs j
        where j.id = p_job_id
          and j.owner_id = generation_quote_claims.owner_id
          and j.kind = generation_quote_claims.kind
     )
  returning true;
$$;

create or replace function public.release_generation_quote_claim(p_claim_id uuid)
returns boolean
language sql security definer
set search_path = pg_catalog, public
as $$
  delete from public.generation_quote_claims
   where id = p_claim_id and job_id is null
  returning true;
$$;

revoke all on function public.claim_generation_quote(uuid,text,text,integer) from public, anon, authenticated;
revoke all on function public.attach_generation_quote_claim(uuid,uuid) from public, anon, authenticated;
revoke all on function public.release_generation_quote_claim(uuid) from public, anon, authenticated;
grant execute on function public.claim_generation_quote(uuid,text,text,integer) to service_role;
grant execute on function public.attach_generation_quote_claim(uuid,uuid) to service_role;
grant execute on function public.release_generation_quote_claim(uuid) to service_role;
