-- PROPOSED ONLY. Depends on 20261203_customer_wallet_ledger.sql.
-- Apply only to a disposable PostgreSQL 17 fixture until migration history and owner approval are complete.
-- This extension binds one wallet hold, one queued generation job, and one outbox event
-- inside a single database transaction. It does not submit work to a provider.

alter table public.customer_wallet_holds
  add column if not exists price_snapshot_digest text,
  add column if not exists generation_job_id uuid;

alter table public.customer_wallet_holds
  add constraint customer_wallet_hold_snapshot_digest_format
  check (price_snapshot_digest is null or price_snapshot_digest ~ '^[0-9a-f]{64}$');

create table if not exists public.customer_generation_jobs (
  id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete restrict,
  idempotency_key text not null check (idempotency_key ~ '^[0-9a-f]{64}$'),
  request_fingerprint text not null check (request_fingerprint ~ '^[0-9a-f]{64}$'),
  quote_id text not null check (length(quote_id) between 1 and 128),
  price_snapshot_id text not null check (length(price_snapshot_id) between 1 and 128),
  price_snapshot_version integer not null check (price_snapshot_version > 0),
  price_snapshot_digest text not null check (price_snapshot_digest ~ '^[0-9a-f]{64}$'),
  provider_budget_micro_usd bigint not null check (provider_budget_micro_usd >= 0),
  state text not null default 'queued' check (state in (
    'queued','submitting','submitted','running','collecting','succeeded',
    'failed','cancel_requested','cancelled','unknown_outcome','reconciliation_required'
  )),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(owner_id,idempotency_key),
  unique(id,owner_id)
);

alter table public.customer_wallet_holds
  add constraint customer_wallet_hold_generation_job_fk
  foreign key (generation_job_id,owner_id)
  references public.customer_generation_jobs(id,owner_id)
  on delete restrict;

create unique index if not exists customer_wallet_hold_generation_job_unique
  on public.customer_wallet_holds(generation_job_id)
  where generation_job_id is not null;

create table if not exists public.generation_outbox (
  id uuid primary key,
  job_id uuid not null references public.customer_generation_jobs(id) on delete restrict,
  event_type text not null check (event_type = 'generation.submit'),
  event_key text not null check (length(event_key) between 16 and 160),
  state text not null default 'pending' check (state in ('pending','leased','delivered','dead')),
  attempt integer not null default 0 check (attempt >= 0),
  fencing_token bigint not null default 0 check (fencing_token >= 0),
  lease_owner text,
  lease_expires_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(job_id,event_type),
  unique(event_key),
  check (
    (state='leased' and lease_owner is not null and lease_expires_at is not null and fencing_token > 0)
    or state<>'leased'
  )
);

create index if not exists generation_outbox_pending_idx
  on public.generation_outbox(created_at,id) where state='pending';
create index if not exists generation_outbox_expired_lease_idx
  on public.generation_outbox(lease_expires_at,id) where state='leased';

alter table public.customer_generation_jobs enable row level security;
alter table public.generation_outbox enable row level security;
revoke all on public.customer_generation_jobs,public.generation_outbox
  from public,anon,authenticated,service_role;

-- SECURITY DEFINER function is service-role-only. The caller must derive owner_id
-- from the verified access token; never accept an arbitrary client-supplied owner.
create or replace function public.admit_generation_atomically(
  p_owner_id uuid,
  p_idempotency_key text,
  p_request_fingerprint text,
  p_job_id uuid,
  p_outbox_id uuid,
  p_outbox_event_key text,
  p_quote_id text,
  p_price_snapshot_id text,
  p_price_snapshot_version integer,
  p_price_snapshot_digest text,
  p_credits bigint,
  p_provider_budget_micro_usd bigint
) returns table(outcome text,job_id uuid,hold_id uuid,outbox_id uuid)
language plpgsql
security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare
  v_job public.customer_generation_jobs%rowtype;
  v_hold public.customer_wallet_holds%rowtype;
  v_outbox public.generation_outbox%rowtype;
  v_hold_id uuid;
begin
  if p_owner_id is null
    or p_idempotency_key is null or p_idempotency_key !~ '^[0-9a-f]{64}$'
    or p_request_fingerprint is null or p_request_fingerprint !~ '^[0-9a-f]{64}$'
    or p_job_id is null or p_outbox_id is null
    or p_outbox_event_key is null or length(p_outbox_event_key) not between 16 and 160
    or p_quote_id is null or length(p_quote_id) not between 1 and 128
    or p_price_snapshot_id is null or length(p_price_snapshot_id) not between 1 and 128
    or p_price_snapshot_version is null or p_price_snapshot_version<1
    or p_price_snapshot_digest is null or p_price_snapshot_digest !~ '^[0-9a-f]{64}$'
    or p_credits is null or p_credits<=0 or p_credits>1000000000
    or p_provider_budget_micro_usd is null or p_provider_budget_micro_usd<0 then
    raise exception 'invalid atomic generation admission' using errcode='22023';
  end if;

  -- Account is always the first lock for every wallet mutation.
  insert into public.customer_wallet_accounts(owner_id)
    values(p_owner_id) on conflict(owner_id) do nothing;
  perform 1 from public.customer_wallet_accounts
    where owner_id=p_owner_id for update;

  -- Exact replay returns the existing bundle; any immutable mismatch conflicts.
  select * into v_job from public.customer_generation_jobs
    where owner_id=p_owner_id and idempotency_key=p_idempotency_key;
  if found then
    select * into v_hold from public.customer_wallet_holds
      where generation_job_id=v_job.id;
    select * into v_outbox from public.generation_outbox
      where job_id=v_job.id and event_type='generation.submit';
    if v_job.id=p_job_id
      and v_job.request_fingerprint=p_request_fingerprint
      and v_job.quote_id=p_quote_id
      and v_job.price_snapshot_id=p_price_snapshot_id
      and v_job.price_snapshot_version=p_price_snapshot_version
      and v_job.price_snapshot_digest=p_price_snapshot_digest
      and v_job.provider_budget_micro_usd=p_provider_budget_micro_usd
      and found is not null then
      -- Re-fetch records explicitly; FOUND is overwritten by each SELECT.
      if v_hold.id is not null
        and v_hold.owner_id=p_owner_id
        and v_hold.idempotency_key=p_idempotency_key
        and v_hold.request_fingerprint=p_request_fingerprint
        and v_hold.quote_id=p_quote_id
        and v_hold.price_snapshot_id=p_price_snapshot_id
        and v_hold.price_snapshot_version=p_price_snapshot_version
        and v_hold.price_snapshot_digest=p_price_snapshot_digest
        and v_hold.held_credits=p_credits
        and v_outbox.id=p_outbox_id
        and v_outbox.event_key=p_outbox_event_key then
        return query select 'duplicate'::text,v_job.id,v_hold.id,v_outbox.id;
        return;
      end if;
    end if;
    return query select 'conflict'::text,v_job.id,null::uuid,null::uuid;
    return;
  end if;

  -- An old standalone hold with this idempotency key cannot be silently adopted.
  select * into v_hold from public.customer_wallet_holds
    where owner_id=p_owner_id and idempotency_key=p_idempotency_key;
  if found then
    return query select 'orphan_hold_conflict'::text,null::uuid,v_hold.id,null::uuid;
    return;
  end if;

  update public.customer_wallet_accounts
    set available_credits=available_credits-p_credits,
        held_credits=held_credits+p_credits,
        updated_at=now()
    where owner_id=p_owner_id and available_credits>=p_credits;
  if not found then
    return query select 'insufficient_balance'::text,null::uuid,null::uuid,null::uuid;
    return;
  end if;

  insert into public.customer_generation_jobs(
    id,owner_id,idempotency_key,request_fingerprint,quote_id,
    price_snapshot_id,price_snapshot_version,price_snapshot_digest,
    provider_budget_micro_usd,state
  ) values (
    p_job_id,p_owner_id,p_idempotency_key,p_request_fingerprint,p_quote_id,
    p_price_snapshot_id,p_price_snapshot_version,p_price_snapshot_digest,
    p_provider_budget_micro_usd,'queued'
  );

  insert into public.customer_wallet_holds(
    owner_id,idempotency_key,request_fingerprint,quote_id,
    price_snapshot_id,price_snapshot_version,price_snapshot_digest,
    held_credits,generation_job_id
  ) values (
    p_owner_id,p_idempotency_key,p_request_fingerprint,p_quote_id,
    p_price_snapshot_id,p_price_snapshot_version,p_price_snapshot_digest,
    p_credits,p_job_id
  ) returning id into v_hold_id;

  insert into public.customer_wallet_ledger(
    owner_id,event_key,event_type,available_delta,held_delta,hold_id,
    price_snapshot_id,price_snapshot_version
  ) values (
    p_owner_id,'hold:'||v_hold_id::text,'generation_hold',-p_credits,p_credits,
    v_hold_id,p_price_snapshot_id,p_price_snapshot_version
  );

  insert into public.generation_outbox(
    id,job_id,event_type,event_key,state
  ) values (
    p_outbox_id,p_job_id,'generation.submit',p_outbox_event_key,'pending'
  );

  return query select 'admitted'::text,p_job_id,v_hold_id,p_outbox_id;
end;
$$;

revoke all on function public.admit_generation_atomically(
  uuid,text,text,uuid,uuid,text,text,text,integer,text,bigint,bigint
) from public,anon,authenticated;
grant execute on function public.admit_generation_atomically(
  uuid,text,text,uuid,uuid,text,text,text,integer,text,bigint,bigint
) to service_role;
