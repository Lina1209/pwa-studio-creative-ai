-- PROPOSAL ONLY. Apply after 0012-0014 on disposable PostgreSQL 17.
-- Durable provider attempt journal; this SQL never calls an external provider.
begin;
create table public.generation_provider_attempts (
 id uuid primary key default gen_random_uuid(),
 job_id uuid not null references public.generation_jobs(id) on delete cascade,
 job_attempt integer not null check(job_attempt between 1 and 8),
 provider text not null check(char_length(btrim(provider)) between 1 and 100),
 model text not null check(char_length(btrim(model)) between 1 and 200),
 provider_idempotency_key text not null check(char_length(provider_idempotency_key) between 16 and 200),
 request_hash text not null check(request_hash ~ '^[0-9a-f]{64}$'),
 state text not null default 'prepared' check(state in ('prepared','submitted','succeeded','failed','unknown')),
 provider_request_id text,
 result_reference text,
 safe_error_code text,
 submitted_at timestamptz,
 finished_at timestamptz,
 created_at timestamptz not null default now(),
 updated_at timestamptz not null default now(),
 unique(job_id,job_attempt),
 unique(provider,provider_idempotency_key),
 check((state in ('succeeded','failed') and finished_at is not null) or (state in ('prepared','submitted','unknown') and finished_at is null)),
 check(state='prepared' or submitted_at is not null),
 check(safe_error_code is null or safe_error_code ~ '^[a-zA-Z0-9_.-]{1,100}$'),
 check(result_reference is null or char_length(result_reference)<=500)
);
create index generation_provider_attempts_job_idx on public.generation_provider_attempts(job_id,job_attempt desc);
alter table public.generation_provider_attempts enable row level security;
revoke all on public.generation_provider_attempts from public,anon,authenticated;
grant all on public.generation_provider_attempts to service_role;

create function public.prepare_generation_provider_attempt(p_job_id uuid,p_worker_lease_token uuid,p_provider_idempotency_key text,p_request_hash text)
returns table(attempt_id uuid,attempt_state text,provider_idempotency_key text)
language plpgsql security definer set search_path=''
as $$
declare v_job public.generation_jobs%rowtype; v_attempt public.generation_provider_attempts%rowtype;
begin
 if p_provider_idempotency_key is null or char_length(p_provider_idempotency_key) not between 16 and 200
 or p_request_hash is null or p_request_hash !~ '^[0-9a-f]{64}$' then
  raise exception 'Invalid provider attempt identity' using errcode='22023';
 end if;
 select * into v_job from public.generation_jobs j
 where j.id=p_job_id and j.status='running' and j.lease_token=p_worker_lease_token
 and j.lease_expires_at>pg_catalog.clock_timestamp() for update;
 if not found then raise exception 'Worker lease is stale or job is not running' using errcode='55000'; end if;
 insert into public.generation_provider_attempts(job_id,job_attempt,provider,model,provider_idempotency_key,request_hash)
 values(v_job.id,v_job.attempt_count,v_job.provider,v_job.model,p_provider_idempotency_key,p_request_hash)
 on conflict(job_id,job_attempt) do nothing;
 select * into v_attempt from public.generation_provider_attempts a
 where a.job_id=v_job.id and a.job_attempt=v_job.attempt_count for update;
 if v_attempt.request_hash is distinct from p_request_hash or v_attempt.provider is distinct from v_job.provider
 or v_attempt.model is distinct from v_job.model or v_attempt.provider_idempotency_key is distinct from p_provider_idempotency_key then
  raise exception 'Provider attempt identity mismatch; operator reconciliation required' using errcode='55000';
 end if;
 return query select v_attempt.id,v_attempt.state,v_attempt.provider_idempotency_key;
end $$;

create function public.mark_generation_provider_submitted(p_attempt_id uuid,p_worker_lease_token uuid,p_provider_request_id text default null)
returns boolean language plpgsql security definer set search_path=''
as $$
declare v_count integer;
begin
 update public.generation_provider_attempts a set state=case when a.state='prepared' then 'submitted' else a.state end,
 submitted_at=coalesce(a.submitted_at,pg_catalog.clock_timestamp()),
 provider_request_id=coalesce(a.provider_request_id,p_provider_request_id),updated_at=pg_catalog.clock_timestamp()
 from public.generation_jobs j where a.id=p_attempt_id and j.id=a.job_id and j.status='running'
 and j.lease_token=p_worker_lease_token and j.lease_expires_at>pg_catalog.clock_timestamp()
 and a.state in ('prepared','submitted','unknown');
 get diagnostics v_count=row_count; return v_count=1;
end $$;

create function public.record_generation_provider_outcome(p_attempt_id uuid,p_worker_lease_token uuid,p_outcome text,p_result_reference text default null,p_safe_error_code text default null)
returns boolean language plpgsql security definer set search_path=''
as $$
declare v_count integer;
begin
 if p_outcome not in ('succeeded','failed','unknown')
 or (p_safe_error_code is not null and p_safe_error_code !~ '^[a-zA-Z0-9_.-]{1,100}$')
 or (p_result_reference is not null and char_length(p_result_reference)>500)
 or (p_outcome='succeeded' and p_result_reference is null) then
  raise exception 'Invalid provider outcome' using errcode='22023';
 end if;
 update public.generation_provider_attempts a set state=p_outcome,
 result_reference=case when p_outcome='succeeded' then p_result_reference else null end,
 safe_error_code=p_safe_error_code,
 finished_at=case when p_outcome in ('succeeded','failed') then pg_catalog.clock_timestamp() else null end,
 updated_at=pg_catalog.clock_timestamp()
 from public.generation_jobs j where a.id=p_attempt_id and j.id=a.job_id and j.status='running'
 and j.lease_token=p_worker_lease_token and j.lease_expires_at>pg_catalog.clock_timestamp()
 and a.state in ('prepared','submitted','unknown');
 get diagnostics v_count=row_count; return v_count=1;
end $$;

revoke all on function public.prepare_generation_provider_attempt(uuid,uuid,text,text) from public,anon,authenticated;
revoke all on function public.mark_generation_provider_submitted(uuid,uuid,text) from public,anon,authenticated;
revoke all on function public.record_generation_provider_outcome(uuid,uuid,text,text,text) from public,anon,authenticated;
grant execute on function public.prepare_generation_provider_attempt(uuid,uuid,text,text) to service_role;
grant execute on function public.mark_generation_provider_submitted(uuid,uuid,text) to service_role;
grant execute on function public.record_generation_provider_outcome(uuid,uuid,text,text,text) to service_role;
comment on table public.generation_provider_attempts is 'Backend-only provider attempt journal. Never store API keys, raw prompts, or raw provider responses.';
commit;
