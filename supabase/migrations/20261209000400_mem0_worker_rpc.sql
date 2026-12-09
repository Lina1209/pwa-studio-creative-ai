-- Public service-role-only RPC bridge for the private Mem0 worker.
-- No client role receives execute rights. Canonical notes remain in public.assistant_memories.

alter table private.mem0_memory_map
  add column if not exists consent_version bigint not null default 0
  check (consent_version >= 0);

alter table private.mem0_memory_map
  drop constraint if exists mem0_memory_map_user_id_assistant_id_source_note_id_key;

create unique index if not exists mem0_memory_map_generation_unique
  on private.mem0_memory_map(user_id, assistant_id, source_note_id, consent_version);

-- One active job per owner/assistant space. This intentionally serializes note and
-- namespace events, preserving order across multiple worker instances.
create or replace function private.claim_mem0_sync_events(p_limit integer default 10, p_lease_seconds integer default 60)
returns setof private.mem0_sync_outbox
language plpgsql
security definer
set search_path = pg_catalog, private
as $mem0_worker$
begin
  if p_limit < 1 or p_limit > 50 or p_lease_seconds < 10 or p_lease_seconds > 600 then
    raise exception 'Invalid Mem0 queue claim bounds.' using errcode = '22023';
  end if;

  update private.mem0_sync_outbox
     set status = 'dead', claim_token = null, locked_until = null,
         last_error_code = coalesce(last_error_code, 'retry_limit')
   where attempts >= 8
     and (status in ('pending','retry') or (status = 'processing' and locked_until < now()));

  return query
  with candidates as (
    select q.id
      from private.mem0_sync_outbox q
     where q.attempts < 8
       and (
         (q.status in ('pending','retry') and q.available_at <= now())
         or (q.status = 'processing' and q.locked_until < now())
       )
       and q.id = (
         select first_event.id
           from private.mem0_sync_outbox first_event
          where first_event.user_id = q.user_id
            and first_event.assistant_id = q.assistant_id
            and first_event.attempts < 8
            and (
              (first_event.status in ('pending','retry') and first_event.available_at <= now())
              or (first_event.status = 'processing' and first_event.locked_until < now())
            )
          order by first_event.available_at, first_event.id
          limit 1
       )
       and not exists (
         select 1 from private.mem0_sync_outbox active
          where active.user_id = q.user_id
            and active.assistant_id = q.assistant_id
            and active.status = 'processing'
            and active.locked_until >= now()
       )
     order by q.available_at, q.id
     limit p_limit
     for update of q skip locked
  )
  update private.mem0_sync_outbox q
     set status = 'processing',
         attempts = q.attempts + 1,
         claim_token = gen_random_uuid(),
         locked_until = now() + make_interval(secs => p_lease_seconds)
    from candidates c
   where q.id = c.id
  returning q.*;
end;
$mem0_worker$;

create or replace function public.mem0_claim_sync_events(p_limit integer default 10, p_lease_seconds integer default 60)
returns setof jsonb
language sql
security definer
set search_path = pg_catalog, private
as $mem0_rpc$
  select to_jsonb(q) from private.claim_mem0_sync_events(p_limit, p_lease_seconds) q;
$mem0_rpc$;

create or replace function public.mem0_renew_sync_event(
  p_event_id bigint, p_claim_token uuid, p_lease_seconds integer default 120
)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, private
as $mem0_rpc$
declare changed integer;
begin
  if p_lease_seconds < 10 or p_lease_seconds > 600 then
    raise exception 'Invalid Mem0 lease duration.' using errcode = '22023';
  end if;
  update private.mem0_sync_outbox
     set locked_until = now() + make_interval(secs => p_lease_seconds)
   where id = p_event_id and status = 'processing' and claim_token = p_claim_token;
  get diagnostics changed = row_count;
  return changed = 1;
end;
$mem0_rpc$;

create or replace function public.mem0_complete_sync_event(p_event_id bigint, p_claim_token uuid)
returns boolean
language sql
security definer
set search_path = pg_catalog, private
as $$
  select private.complete_mem0_sync_event(p_event_id, p_claim_token);
$$;

create or replace function public.mem0_fail_sync_event(p_event_id bigint, p_claim_token uuid, p_error_code text)
returns text
language sql
security definer
set search_path = pg_catalog, private
as $$
  select private.fail_mem0_sync_event(p_event_id, p_claim_token, p_error_code);
$$;

create or replace function public.mem0_get_consent_state(p_user_id uuid, p_assistant_id text)
returns table(enabled boolean, consent_version bigint)
language sql
security definer
set search_path = pg_catalog, public
as $$
  select s.enabled, s.mem0_consent_version
    from public.assistant_memory_settings s
   where s.user_id = p_user_id and s.assistant_id = p_assistant_id;
$$;

create or replace function public.mem0_set_memory_map(
  p_user_id uuid, p_assistant_id text, p_source_note_id uuid,
  p_mem0_memory_id uuid, p_consent_version bigint
)
returns void
language sql
security definer
set search_path = pg_catalog, private
as $$
  insert into private.mem0_memory_map(user_id, assistant_id, source_note_id, mem0_memory_id, consent_version, updated_at)
  values (p_user_id, p_assistant_id, p_source_note_id, p_mem0_memory_id, p_consent_version, now())
  on conflict (user_id, assistant_id, source_note_id, consent_version)
  do update set mem0_memory_id = excluded.mem0_memory_id, updated_at = now();
$$;

create or replace function public.mem0_get_memory_map(
  p_user_id uuid, p_assistant_id text, p_source_note_id uuid, p_consent_version bigint
)
returns table(mem0_memory_id uuid)
language sql
security definer
set search_path = pg_catalog, private
as $$
  select m.mem0_memory_id from private.mem0_memory_map m
   where m.user_id = p_user_id and m.assistant_id = p_assistant_id
     and m.source_note_id = p_source_note_id and m.consent_version = p_consent_version;
$$;

create or replace function public.mem0_delete_memory_map(
  p_user_id uuid, p_assistant_id text, p_source_note_id uuid, p_consent_version bigint
)
returns boolean
language plpgsql
security definer
set search_path = pg_catalog, private
as $$
declare changed integer;
begin
  delete from private.mem0_memory_map
   where user_id = p_user_id and assistant_id = p_assistant_id
     and source_note_id = p_source_note_id and consent_version = p_consent_version;
  get diagnostics changed = row_count;
  return changed > 0;
end;
$$;

create or replace function public.mem0_clear_generation_map(
  p_user_id uuid, p_assistant_id text, p_consent_version bigint
)
returns integer
language plpgsql
security definer
set search_path = pg_catalog, private
as $$
declare changed integer;
begin
  delete from private.mem0_memory_map
   where user_id = p_user_id and assistant_id = p_assistant_id
     and consent_version = p_consent_version;
  get diagnostics changed = row_count;
  return changed;
end;
$$;

revoke all on function public.mem0_claim_sync_events(integer, integer) from public, anon, authenticated;
revoke all on function public.mem0_complete_sync_event(bigint, uuid) from public, anon, authenticated;
revoke all on function public.mem0_renew_sync_event(bigint, uuid, integer) from public, anon, authenticated;
revoke all on function public.mem0_fail_sync_event(bigint, uuid, text) from public, anon, authenticated;
revoke all on function public.mem0_get_consent_state(uuid, text) from public, anon, authenticated;
revoke all on function public.mem0_set_memory_map(uuid, text, uuid, uuid, bigint) from public, anon, authenticated;
revoke all on function public.mem0_get_memory_map(uuid, text, uuid, bigint) from public, anon, authenticated;
revoke all on function public.mem0_delete_memory_map(uuid, text, uuid, bigint) from public, anon, authenticated;
revoke all on function public.mem0_clear_generation_map(uuid, text, bigint) from public, anon, authenticated;

grant execute on function public.mem0_claim_sync_events(integer, integer) to service_role;
grant execute on function public.mem0_complete_sync_event(bigint, uuid) to service_role;
grant execute on function public.mem0_renew_sync_event(bigint, uuid, integer) to service_role;
grant execute on function public.mem0_fail_sync_event(bigint, uuid, text) to service_role;
grant execute on function public.mem0_get_consent_state(uuid, text) to service_role;
grant execute on function public.mem0_set_memory_map(uuid, text, uuid, uuid, bigint) to service_role;
grant execute on function public.mem0_get_memory_map(uuid, text, uuid, bigint) to service_role;
grant execute on function public.mem0_delete_memory_map(uuid, text, uuid, bigint) to service_role;
grant execute on function public.mem0_clear_generation_map(uuid, text, bigint) to service_role;
