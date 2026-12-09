-- Fence stale Mem0 events across consent off/on transitions.
-- This migration is repository-only until separately reviewed and approved.

alter table public.assistant_memory_settings
  add column if not exists mem0_consent_version bigint not null default 0
  check (mem0_consent_version >= 0);

create or replace function private.bump_mem0_consent_version()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog
as $mem0_fence$
begin
  if tg_op = 'UPDATE' and old.enabled is distinct from new.enabled then
    new.mem0_consent_version := old.mem0_consent_version + 1;
  end if;
  return new;
end;
$mem0_fence$;

revoke all on function private.bump_mem0_consent_version() from public, anon, authenticated;
drop trigger if exists assistant_memory_settings_bump_mem0_version on public.assistant_memory_settings;
create trigger assistant_memory_settings_bump_mem0_version
  before update of enabled on public.assistant_memory_settings
  for each row execute function private.bump_mem0_consent_version();

create or replace function private.enqueue_mem0_note_change()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, private
as $mem0_fence$
declare
  row_user uuid;
  row_assistant text;
  row_id uuid;
  row_payload jsonb;
  consent boolean;
  consent_version bigint;
begin
  if tg_op = 'DELETE' then
    row_user := old.user_id; row_assistant := old.assistant_id; row_id := old.id;
    row_payload := jsonb_build_object('category', old.category, 'content', old.content);
  else
    row_user := new.user_id; row_assistant := new.assistant_id; row_id := new.id;
    row_payload := jsonb_build_object('category', new.category, 'content', new.content);
  end if;

  select enabled, mem0_consent_version
    into consent, consent_version
    from public.assistant_memory_settings
   where user_id = row_user and assistant_id = row_assistant;

  row_payload := row_payload || jsonb_build_object('consent_version', consent_version);

  if tg_op = 'DELETE' then
    insert into private.mem0_sync_outbox(user_id, assistant_id, event_type, source_note_id, payload)
    values (row_user, row_assistant, 'delete_note', row_id, jsonb_build_object('consent_version', consent_version));
    return old;
  elsif consent is true then
    insert into private.mem0_sync_outbox(user_id, assistant_id, event_type, source_note_id, payload)
    values (row_user, row_assistant, 'upsert_note', row_id, row_payload);
  end if;
  return new;
end;
$mem0_fence$;
revoke all on function private.enqueue_mem0_note_change() from public, anon, authenticated;

create or replace function private.enqueue_mem0_consent_change()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, private
as $mem0_fence$
begin
  if tg_op = 'UPDATE' and old.enabled is distinct from new.enabled then
    if new.enabled is false then
      insert into private.mem0_sync_outbox(user_id, assistant_id, event_type, payload)
      values (new.user_id, new.assistant_id, 'delete_namespace',
              jsonb_build_object(
                'consent_version', new.mem0_consent_version,
                'target_consent_version', old.mem0_consent_version
              ));
    elsif new.enabled is true then
      insert into private.mem0_sync_outbox(user_id, assistant_id, event_type, payload)
      values (new.user_id, new.assistant_id, 'sync_namespace',
              jsonb_build_object('consent_version', new.mem0_consent_version));
    end if;
  elsif tg_op = 'INSERT' and new.enabled is true then
    insert into private.mem0_sync_outbox(user_id, assistant_id, event_type, payload)
    values (new.user_id, new.assistant_id, 'sync_namespace',
            jsonb_build_object('consent_version', new.mem0_consent_version));
  end if;
  return new;
end;
$mem0_fence$;
revoke all on function private.enqueue_mem0_consent_change() from public, anon, authenticated;
