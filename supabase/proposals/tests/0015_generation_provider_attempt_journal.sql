-- PROPOSAL TEST ONLY. Run after 0012-0015 on disposable PostgreSQL 17.
begin;
do $$
declare v_user uuid; v_job uuid; v_event uuid; v_created boolean; v_claim record; v_attempt record; v_again record; v_ok boolean;
begin
 select id into v_user from auth.users order by created_at limit 1;
 if v_user is null then raise exception 'Missing disposable user fixture'; end if;
 select job_id,event_id,created into v_job,v_event,v_created from public.create_generation_job_with_outbox(
 v_user,null,'image_generation','provider_test','model','provider-journal-key-01',repeat('c',64),'{"test":"provider-journal"}'::jsonb);
 select * into v_claim from public.claim_generation_jobs('provider-worker',1,60);
 if v_claim.job_id is distinct from v_job then raise exception 'Job claim failed'; end if;
 select * into v_attempt from public.prepare_generation_provider_attempt(v_job,v_claim.lease_token,'provider-idem-key-000001',repeat('d',64));
 if v_attempt.attempt_state<>'prepared' then raise exception 'Expected prepared state'; end if;
 select * into v_again from public.prepare_generation_provider_attempt(v_job,v_claim.lease_token,'provider-idem-key-000001',repeat('d',64));
 if v_again.attempt_id is distinct from v_attempt.attempt_id or v_again.provider_idempotency_key is distinct from v_attempt.provider_idempotency_key then
  raise exception 'Retry did not reuse provider attempt identity'; end if;
 v_ok:=public.mark_generation_provider_submitted(v_attempt.attempt_id,v_claim.lease_token,'provider-request-123');
 if not v_ok then raise exception 'Could not mark submission'; end if;
 v_ok:=public.record_generation_provider_outcome(v_attempt.attempt_id,v_claim.lease_token,'unknown',null,'response_timeout');
 if not v_ok then raise exception 'Could not record ambiguous outcome'; end if;
 select * into v_again from public.prepare_generation_provider_attempt(v_job,v_claim.lease_token,'provider-idem-key-000001',repeat('d',64));
 if v_again.attempt_state<>'unknown' or v_again.provider_idempotency_key<>'provider-idem-key-000001' then raise exception 'Unknown outcome lost stable key'; end if;
 begin
  perform * from public.prepare_generation_provider_attempt(v_job,v_claim.lease_token,'provider-idem-key-000002',repeat('e',64));
  raise exception 'Changed provider identity should fail';
 exception when sqlstate '55000' then null; end;
 update public.generation_jobs set lease_expires_at=pg_catalog.clock_timestamp()-interval '1 second' where id=v_job;
 v_ok:=public.mark_generation_provider_submitted(v_attempt.attempt_id,v_claim.lease_token,'late-provider-id');
 if v_ok then raise exception 'Stale worker mutated provider journal'; end if;
end $$;
rollback;
