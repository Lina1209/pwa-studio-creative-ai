-- Fenced worker receipts, delayed polling, and atomic successful completion.
-- Provider credentials/calls and worker deployment remain separate release gates.

-- The canonical live media_assets contract may not carry the legacy
-- generation_job_id column. Add it additively so generated MP4s can be linked
-- and verified by the completion RPC on both legacy and canonical schemas.
alter table public.media_assets
  add column if not exists generation_job_id uuid
  references public.generation_jobs(id) on delete set null;
create index if not exists media_assets_generation_job_id_idx
  on public.media_assets(generation_job_id)
  where generation_job_id is not null;

create or replace function public.record_kling_video_provider_receipt(
  p_job_id uuid, p_worker_id text, p_lease_token uuid,
  p_provider_job_id text, p_provider_status text
) returns text
language plpgsql security definer set search_path='' as $receipt$
declare v_job public.video_generation_jobs%rowtype;
begin
  if p_job_id is null or p_worker_id is null or p_lease_token is null
     or p_provider_job_id is null
     or pg_catalog.length(pg_catalog.btrim(p_provider_job_id)) not between 1 and 128
     or p_provider_job_id !~ '^[A-Za-z0-9_-]+$'
     or p_provider_status not in ('submitted','processing','succeeded','failed') then
    raise exception 'invalid_kling_provider_receipt';
  end if;
  select * into v_job from public.video_generation_jobs where id=p_job_id for update;
  if not found then raise exception 'video_generation_job_not_found'; end if;
  if v_job.status <> 'processing' or v_job.lease_owner <> p_worker_id
     or v_job.lease_token <> p_lease_token
     or v_job.lease_expires_at <= pg_catalog.now() or v_job.provider <> 'kling' then
    raise exception 'stale_video_generation_job_lease';
  end if;
  if v_job.provider_job_id is not null and v_job.provider_job_id <> p_provider_job_id then
    raise exception 'kling_provider_receipt_conflict';
  end if;
  update public.video_generation_jobs set provider_job_id=p_provider_job_id,
    updated_at=pg_catalog.now() where id=p_job_id;
  insert into public.video_generation_job_events(
    job_id,owner_id,event_type,from_status,to_status,event_data
  ) values (
    p_job_id,v_job.owner_id,'provider.receipt_recorded','processing','processing',
    pg_catalog.jsonb_build_object('provider','kling','provider_status',p_provider_status)
  );
  return 'recorded';
end;
$receipt$;

create or replace function public.defer_kling_video_generation_job(
  p_job_id uuid, p_worker_id text, p_lease_token uuid,
  p_delay_seconds integer default 30
) returns text
language plpgsql security definer set search_path='' as $defer$
declare v_job public.video_generation_jobs%rowtype;
begin
  if p_job_id is null or p_worker_id is null or p_lease_token is null
     or p_delay_seconds is null or p_delay_seconds not between 15 and 600 then
    raise exception 'invalid_kling_video_defer';
  end if;
  select * into v_job from public.video_generation_jobs where id=p_job_id for update;
  if not found then raise exception 'video_generation_job_not_found'; end if;
  if v_job.status <> 'processing' or v_job.lease_owner <> p_worker_id
     or v_job.lease_token <> p_lease_token
     or v_job.lease_expires_at <= pg_catalog.now() or v_job.provider <> 'kling'
     or v_job.provider_job_id is null then
    raise exception 'stale_or_unsubmitted_video_generation_job';
  end if;
  update public.video_generation_jobs set status='queued',
    lease_owner=null,lease_token=null,lease_expires_at=null,
    -- Polling an already-submitted provider task is not a new submission attempt.
    worker_attempts=pg_catalog.greatest(worker_attempts-1,0),
    available_at=pg_catalog.now()+pg_catalog.make_interval(secs=>p_delay_seconds),
    updated_at=pg_catalog.now() where id=p_job_id;
  insert into public.video_generation_job_events(
    job_id,owner_id,event_type,from_status,to_status,event_data
  ) values (
    p_job_id,v_job.owner_id,'job.deferred','processing','queued',
    pg_catalog.jsonb_build_object('delay_seconds',p_delay_seconds,'provider','kling')
  );
  return 'deferred';
end;
$defer$;

create or replace function public.complete_kling_video_generation_job(
  p_job_id uuid, p_worker_id text, p_lease_token uuid,
  p_media_asset_id uuid
) returns table(outcome text, financial_link_id uuid)
language plpgsql security definer set search_path='' as $complete$
declare
  v_job public.video_generation_jobs%rowtype;
  v_asset public.media_assets%rowtype;
  v_link public.creative_job_financial_links%rowtype;
begin
  if p_job_id is null or p_worker_id is null or p_lease_token is null or p_media_asset_id is null then
    raise exception 'invalid_kling_video_completion';
  end if;
  select * into v_job from public.video_generation_jobs where id=p_job_id for update;
  if not found then raise exception 'video_generation_job_not_found'; end if;
  if v_job.status <> 'processing' or v_job.lease_owner <> p_worker_id
     or v_job.lease_token <> p_lease_token
     or v_job.lease_expires_at <= pg_catalog.now() or v_job.provider <> 'kling'
     or v_job.provider_job_id is null then
    raise exception 'stale_or_unsubmitted_video_generation_job';
  end if;
  select * into v_asset from public.media_assets
   where id=p_media_asset_id and owner_id=v_job.owner_id
     and generation_job_id=p_job_id and file_type='video/mp4';
  if not found then raise exception 'kling_video_result_asset_not_owned_or_linked'; end if;
  select * into v_link from public.creative_job_financial_links
   where generation_job_id=p_job_id and owner_id=v_job.owner_id for update;
  if not found or v_link.status not in ('reserved','uncertain') then
    raise exception 'kling_video_financial_link_not_open';
  end if;

  -- Kling task succeeded and the private MP4 is durable. Until a verified
  -- per-task billed amount is available, settle the reserved estimate explicitly.
  perform public.finish_creative_job_financials(
    v_link.quote_id,'settled',v_link.estimated_cost_usd,
    'Kling video stored privately; provider usage settled at verified estimate',
    'estimated'
  );

  update public.generation_jobs set status='succeeded',
    actual_cost_usd=v_link.estimated_cost_usd,provider_job_id=v_job.provider_job_id,
    completed_at=pg_catalog.now(),updated_at=pg_catalog.now()
   where id=p_job_id and owner_id=v_job.owner_id and provider='kling';
  if not found then raise exception 'kling_generation_record_missing'; end if;

  update public.video_generation_jobs set status='succeeded',
    lease_owner=null,lease_token=null,lease_expires_at=null,
    completed_at=pg_catalog.now(),updated_at=pg_catalog.now()
   where id=p_job_id;
  insert into public.video_generation_job_events(
    job_id,owner_id,event_type,from_status,to_status,event_data
  ) values (
    p_job_id,v_job.owner_id,'job.succeeded','processing','succeeded',
    pg_catalog.jsonb_build_object(
      'provider','kling','media_asset_id',p_media_asset_id,
      'financial_link_id',v_link.id,'cost_basis','estimated'
    )
  );
  return query select 'succeeded'::text,v_link.id;
end;
$complete$;

create or replace function public.mark_kling_video_generation_uncertain(
  p_job_id uuid, p_worker_id text, p_lease_token uuid, p_reason text
) returns text
language plpgsql security definer set search_path='' as $uncertain$
declare v_job public.video_generation_jobs%rowtype; v_link public.creative_job_financial_links%rowtype;
begin
  if p_job_id is null or p_worker_id is null or p_lease_token is null
     or p_reason is null or pg_catalog.length(p_reason)>200 then
    raise exception 'invalid_kling_video_uncertain_mark';
  end if;
  select * into v_job from public.video_generation_jobs where id=p_job_id for update;
  if not found then raise exception 'video_generation_job_not_found'; end if;
  if v_job.status <> 'processing' or v_job.lease_owner <> p_worker_id
     or v_job.lease_token <> p_lease_token or v_job.lease_expires_at <= pg_catalog.now()
     or v_job.provider <> 'kling' then
    raise exception 'stale_video_generation_job_lease';
  end if;
  select * into v_link from public.creative_job_financial_links
   where generation_job_id=p_job_id and owner_id=v_job.owner_id for update;
  if not found or v_link.status not in ('reserved','uncertain') then
    raise exception 'kling_video_financial_link_not_open';
  end if;
  perform public.finish_creative_job_financials(v_link.quote_id,'uncertain',null,p_reason,'actual');
  update public.generation_jobs set status='failed',error_code='provider_outcome_uncertain',
    error_message=left(p_reason,500),updated_at=pg_catalog.now()
   where id=p_job_id and owner_id=v_job.owner_id;
  update public.video_generation_jobs set status='uncertain',
    lease_owner=null,lease_token=null,lease_expires_at=null,
    error_code='provider_outcome_uncertain',error_message=left(p_reason,500),
    updated_at=pg_catalog.now() where id=p_job_id;
  insert into public.video_generation_job_events(
    job_id,owner_id,event_type,from_status,to_status,event_data
  ) values (
    p_job_id,v_job.owner_id,'job.uncertain','processing','uncertain',
    pg_catalog.jsonb_build_object('provider','kling','reason',left(p_reason,200))
  );
  return 'uncertain';
end;
$uncertain$;

revoke all on function public.record_kling_video_provider_receipt(uuid,text,uuid,text,text) from public,anon,authenticated;
revoke all on function public.defer_kling_video_generation_job(uuid,text,uuid,integer) from public,anon,authenticated;
revoke all on function public.complete_kling_video_generation_job(uuid,text,uuid,uuid) from public,anon,authenticated;
revoke all on function public.mark_kling_video_generation_uncertain(uuid,text,uuid,text) from public,anon,authenticated;
grant execute on function public.record_kling_video_provider_receipt(uuid,text,uuid,text,text) to service_role;
grant execute on function public.defer_kling_video_generation_job(uuid,text,uuid,integer) to service_role;
grant execute on function public.complete_kling_video_generation_job(uuid,text,uuid,uuid) to service_role;
grant execute on function public.mark_kling_video_generation_uncertain(uuid,text,uuid,text) to service_role;
