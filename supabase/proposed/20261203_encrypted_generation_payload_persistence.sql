-- PROPOSED ONLY. Apply only to disposable PostgreSQL 17 until migration history and owner approval.
-- Encrypted request bytes are persisted in the same transaction as the wallet hold,
-- generation job, ledger event and submit outbox event. Plaintext is never stored.
-- Depends on 20261203_atomic_generation_admission.sql.

create table if not exists public.generation_job_payloads (
  job_id uuid primary key,
  owner_id uuid not null,
  provider text not null check (length(provider) between 1 and 80),
  model text not null check (length(model) between 1 and 160),
  modality text not null check (modality in ('text','image','video','audio','music','speech','3d')),
  encryption_version smallint not null check (encryption_version = 1),
  nonce bytea not null check (octet_length(nonce) = 12),
  ciphertext bytea not null check (octet_length(ciphertext) >= 16),
  created_at timestamptz not null default now(),
  foreign key (job_id, owner_id)
    references public.customer_generation_jobs(id, owner_id) on delete restrict
);

alter table public.generation_job_payloads enable row level security;
revoke all on public.generation_job_payloads from public,anon,authenticated,service_role;

create or replace function public.admit_generation_with_encrypted_payload(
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
  p_provider_budget_micro_usd bigint,
  p_provider text,
  p_model text,
  p_modality text,
  p_encryption_version smallint,
  p_nonce_base64 text,
  p_ciphertext_base64 text
) returns table(outcome text,job_id uuid,hold_id uuid,outbox_id uuid)
language plpgsql
security definer
set search_path=pg_catalog,public,pg_temp
as $$
declare
  v_admission record;
  v_existing public.generation_job_payloads%rowtype;
  v_nonce bytea;
  v_ciphertext bytea;
begin
  if p_provider is null or length(p_provider) not between 1 and 80
    or p_model is null or length(p_model) not between 1 and 160
    or p_modality is null or p_modality not in ('text','image','video','audio','music','speech','3d')
    or p_encryption_version is distinct from 1
    or p_nonce_base64 is null or p_ciphertext_base64 is null then
    raise exception 'invalid encrypted generation payload metadata' using errcode='22023';
  end if;

  begin
    v_nonce := decode(p_nonce_base64,'base64');
    v_ciphertext := decode(p_ciphertext_base64,'base64');
  exception when others then
    raise exception 'invalid encrypted generation payload encoding' using errcode='22023';
  end;
  if octet_length(v_nonce) <> 12 or octet_length(v_ciphertext) < 16 then
    raise exception 'invalid encrypted generation payload length' using errcode='22023';
  end if;

  select * into v_admission from public.admit_generation_atomically(
    p_owner_id,p_idempotency_key,p_request_fingerprint,p_job_id,p_outbox_id,
    p_outbox_event_key,p_quote_id,p_price_snapshot_id,p_price_snapshot_version,
    p_price_snapshot_digest,p_credits,p_provider_budget_micro_usd
  );

  if v_admission.outcome in ('admitted','duplicate') then
    select * into v_existing from public.generation_job_payloads
      where generation_job_payloads.job_id=v_admission.job_id;
    if found then
      if v_existing.owner_id <> p_owner_id
        or v_existing.provider <> p_provider
        or v_existing.model <> p_model
        or v_existing.modality <> p_modality
        or v_existing.encryption_version <> p_encryption_version then
        return query select 'payload_conflict'::text,v_admission.job_id,
          v_admission.hold_id,v_admission.outbox_id;
        return;
      end if;
      -- Ciphertext is randomized by AES-GCM; an exact request replay is bound
      -- by the immutable request fingerprint and returns the already stored bytes.
    else
      if v_admission.outcome='duplicate' then
        return query select 'payload_missing_conflict'::text,v_admission.job_id,
          v_admission.hold_id,v_admission.outbox_id;
        return;
      end if;
      insert into public.generation_job_payloads(
        job_id,owner_id,provider,model,modality,encryption_version,nonce,ciphertext
      ) values (
        v_admission.job_id,p_owner_id,p_provider,p_model,p_modality,
        p_encryption_version,v_nonce,v_ciphertext
      );
    end if;
  end if;

  return query select v_admission.outcome,v_admission.job_id,
    v_admission.hold_id,v_admission.outbox_id;
end;
$$;

revoke all on function public.admit_generation_with_encrypted_payload(
  uuid,text,text,uuid,uuid,text,text,text,integer,text,bigint,bigint,
  text,text,text,smallint,text,text
) from public,anon,authenticated;
grant execute on function public.admit_generation_with_encrypted_payload(
  uuid,text,text,uuid,uuid,text,text,text,integer,text,bigint,bigint,
  text,text,text,smallint,text,text
) to service_role;

-- Trusted worker fetch boundary. Returns ciphertext as base64; never plaintext.
create or replace function public.fetch_generation_job_encrypted_payload(p_job_id uuid)
returns table(
  job_id uuid,owner_id uuid,provider text,model text,modality text,
  encryption_version smallint,nonce_base64 text,ciphertext_base64 text
)
language sql
security definer
set search_path=pg_catalog,public,pg_temp
as $$
  select p.job_id,p.owner_id,p.provider,p.model,p.modality,p.encryption_version,
    encode(p.nonce,'base64'),encode(p.ciphertext,'base64')
  from public.generation_job_payloads p
  where p.job_id=p_job_id
$$;

revoke all on function public.fetch_generation_job_encrypted_payload(uuid)
  from public,anon,authenticated;
grant execute on function public.fetch_generation_job_encrypted_payload(uuid)
  to service_role;
