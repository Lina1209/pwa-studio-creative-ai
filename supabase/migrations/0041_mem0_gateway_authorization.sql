-- Private gateway authorization/audit boundary. This is proposal-only until explicitly
-- approved and applied to the intended Supabase project.
create table if not exists private.mem0_gateway_audit (
  id bigserial primary key,
  event_id bigint not null,
  operation text not null check (operation in ('upsert','reconcile','delete_note','delete_generation')),
  owner_id uuid not null,
  assistant_id text not null check (assistant_id in ('kati','pixel','finance_auditor')),
  source_note_id uuid,
  consent_generation bigint not null check (consent_generation >= 0),
  created_at timestamptz not null default now()
);
revoke all on table private.mem0_gateway_audit from public, anon, authenticated;
grant usage on schema private to service_role;
grant select, insert on table private.mem0_gateway_audit to service_role;

create or replace function public.mem0_gateway_authorize_event(
  p_event_id bigint,
  p_claim_token uuid,
  p_owner_id uuid,
  p_assistant_id text,
  p_operation text,
  p_source_note_id uuid default null,
  p_consent_generation bigint default null,
  p_target_generation bigint default null
) returns jsonb
language plpgsql
security definer
set search_path = pg_catalog, public, private
as $mem0_gateway$
declare
  q private.mem0_sync_outbox%rowtype;
  setting public.assistant_memory_settings%rowtype;
  note public.assistant_memories%rowtype;
  mapped uuid;
  event_generation bigint;
  target_generation bigint;
  result jsonb;
begin
  if p_operation not in ('upsert','reconcile','delete_note','delete_generation')
     or p_event_id is null or p_claim_token is null or p_owner_id is null
     or p_assistant_id not in ('kati','pixel','finance_auditor')
     or p_consent_generation is null or p_consent_generation < 0 then
    raise exception 'Invalid Mem0 gateway authorization request.' using errcode='22023';
  end if;

  select * into q from private.mem0_sync_outbox
   where id=p_event_id for update;
  if not found or q.status <> 'processing' or q.claim_token <> p_claim_token
     or q.locked_until is null or q.locked_until < now()
     or q.user_id <> p_owner_id or q.assistant_id <> p_assistant_id then
    raise exception 'Mem0 queue claim is not active.' using errcode='42501';
  end if;

  update private.mem0_sync_outbox
     set locked_until=now()+interval '10 minutes'
   where id=p_event_id and claim_token=p_claim_token and status='processing';

  result := jsonb_build_object('authorized',true,'operation',p_operation);
  if p_operation = 'upsert' then
    if q.event_type <> 'upsert_note' or q.source_note_id is distinct from p_source_note_id
       or (q.payload->>'consent_version')::bigint is distinct from p_consent_generation then
      raise exception 'Mem0 upsert event does not match request.' using errcode='42501';
    end if;
    select * into setting from public.assistant_memory_settings
     where user_id=p_owner_id and assistant_id=p_assistant_id;
    if not found or setting.enabled is not true or setting.mem0_consent_version <> p_consent_generation then
      raise exception 'Mem0 consent is no longer active.' using errcode='42501';
    end if;
    select * into note from public.assistant_memories
     where id=p_source_note_id and user_id=p_owner_id and assistant_id=p_assistant_id;
    if not found then
      result := result || jsonb_build_object('stale',true);
    else
      result := result || jsonb_build_object('note_id',note.id,'note_content',note.content,'category',note.category);
    end if;
  elsif p_operation = 'reconcile' then
    if q.event_type <> 'sync_namespace' or q.source_note_id is not null
       or (q.payload->>'consent_version')::bigint is distinct from p_consent_generation then
      raise exception 'Mem0 reconcile event does not match request.' using errcode='42501';
    end if;
    select * into setting from public.assistant_memory_settings
     where user_id=p_owner_id and assistant_id=p_assistant_id;
    if not found or setting.enabled is not true or setting.mem0_consent_version <> p_consent_generation then
      raise exception 'Mem0 consent is no longer active.' using errcode='42501';
    end if;
  elsif p_operation = 'delete_note' then
    if q.event_type <> 'delete_note' or q.source_note_id is distinct from p_source_note_id
       or (q.payload->>'consent_version')::bigint is distinct from p_consent_generation then
      raise exception 'Mem0 delete event does not match request.' using errcode='42501';
    end if;
    select * into setting from public.assistant_memory_settings
     where user_id=p_owner_id and assistant_id=p_assistant_id;
    if not found or setting.enabled is not true or setting.mem0_consent_version <> p_consent_generation then
      raise exception 'Mem0 consent is no longer active.' using errcode='42501';
    end if;
    select m.mem0_memory_id into mapped from private.mem0_memory_map m
     where m.user_id=p_owner_id and m.assistant_id=p_assistant_id
       and m.source_note_id=p_source_note_id and m.consent_version=p_consent_generation;
    result := result || jsonb_build_object('mapped_memory_id',mapped);
  else
    event_generation := (q.payload->>'consent_version')::bigint;
    target_generation := (q.payload->>'target_consent_version')::bigint;
    if q.event_type <> 'delete_namespace' or q.source_note_id is not null
       or event_generation is distinct from p_consent_generation
       or target_generation is distinct from p_target_generation
       or target_generation + 1 <> event_generation then
      raise exception 'Mem0 namespace deletion event does not match request.' using errcode='42501';
    end if;
    select * into setting from public.assistant_memory_settings
     where user_id=p_owner_id and assistant_id=p_assistant_id;
    if not found or setting.mem0_consent_version < event_generation then
      raise exception 'Mem0 namespace deletion generation is not current.' using errcode='42501';
    end if;
  end if;

  insert into private.mem0_gateway_audit(
    event_id,operation,owner_id,assistant_id,source_note_id,consent_generation
  ) values (p_event_id,p_operation,p_owner_id,p_assistant_id,p_source_note_id,p_consent_generation);
  return result;
end;
$mem0_gateway$;

revoke all on function public.mem0_gateway_authorize_event(bigint,uuid,uuid,text,text,uuid,bigint,bigint) from public, anon, authenticated;
grant execute on function public.mem0_gateway_authorize_event(bigint,uuid,uuid,text,text,uuid,bigint,bigint) to service_role;
