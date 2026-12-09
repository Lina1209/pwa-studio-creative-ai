-- Durable, private bridge between canonical Supabase memories and self-hosted Mem0 OSS.
-- Repository-only proposal. Apply only after full migration-chain and RLS review.
create table if not exists private.mem0_memory_map (
  id bigserial primary key,
  user_id uuid not null,
  assistant_id text not null check (assistant_id in ('kati','pixel','finance_auditor')),
  source_note_id uuid not null,
  mem0_memory_id uuid not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, assistant_id, source_note_id)
);
create index if not exists mem0_memory_map_owner_space_note_idx
  on private.mem0_memory_map(user_id, assistant_id, source_note_id);
revoke all on private.mem0_memory_map from public, anon, authenticated;
grant all on private.mem0_memory_map to service_role;

create table if not exists private.mem0_sync_outbox (
  id bigserial primary key,
  user_id uuid not null,
  assistant_id text not null check (assistant_id in ('kati','pixel','finance_auditor')),
  event_type text not null check (event_type in ('upsert_note','delete_note','delete_namespace','sync_namespace')),
  source_note_id uuid,
  payload jsonb not null default '{}'::jsonb,
  status text not null default 'pending' check (status in ('pending','processing','done','retry','dead')),
  attempts integer not null default 0 check (attempts >= 0),
  available_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  processed_at timestamptz,
  last_error_code text
);
create index if not exists mem0_sync_outbox_pending_idx
  on private.mem0_sync_outbox(status, available_at, id)
  where status in ('pending','retry');
revoke all on private.mem0_sync_outbox from public, anon, authenticated;
grant all on private.mem0_sync_outbox to service_role;

create or replace function private.enqueue_mem0_note_change()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, private
as $$
declare
  row_user uuid;
  row_assistant text;
  row_id uuid;
  row_payload jsonb;
  consent boolean;
begin
  if tg_op = 'DELETE' then
    row_user := old.user_id; row_assistant := old.assistant_id; row_id := old.id;
    row_payload := jsonb_build_object('category', old.category, 'content', old.content);
  else
    row_user := new.user_id; row_assistant := new.assistant_id; row_id := new.id;
    row_payload := jsonb_build_object('category', new.category, 'content', new.content);
  end if;

  select enabled into consent from public.assistant_memory_settings
    where user_id = row_user and assistant_id = row_assistant;

  if tg_op = 'DELETE' then
    insert into private.mem0_sync_outbox(user_id, assistant_id, event_type, source_note_id, payload)
    values (row_user, row_assistant, 'delete_note', row_id, '{}'::jsonb);
    return old;
  elsif consent is true then
    insert into private.mem0_sync_outbox(user_id, assistant_id, event_type, source_note_id, payload)
    values (row_user, row_assistant, 'upsert_note', row_id, row_payload);
  end if;
  return new;
end;
$$;
revoke all on function private.enqueue_mem0_note_change() from public, anon, authenticated;

drop trigger if exists assistant_memories_enqueue_mem0 on public.assistant_memories;
drop trigger if exists assistant_memories_enqueue_mem0_update on public.assistant_memories;
create trigger assistant_memories_enqueue_mem0
  after insert or delete on public.assistant_memories
  for each row execute function private.enqueue_mem0_note_change();
create trigger assistant_memories_enqueue_mem0_update
  after update of content, category on public.assistant_memories
  for each row execute function private.enqueue_mem0_note_change();

create or replace function private.enqueue_mem0_consent_change()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog, public, private
as $$
begin
  if tg_op = 'UPDATE' and old.enabled is distinct from new.enabled then
    if new.enabled is false then
      -- Consent-off immediately gates retrieval in the application; this event
      -- then removes the remote namespace asynchronously and idempotently.
      insert into private.mem0_sync_outbox(user_id, assistant_id, event_type)
      values (new.user_id, new.assistant_id, 'delete_namespace');
    elsif new.enabled is true then
      insert into private.mem0_sync_outbox(user_id, assistant_id, event_type)
      values (new.user_id, new.assistant_id, 'sync_namespace');
    end if;
  elsif tg_op = 'INSERT' and new.enabled is true then
    insert into private.mem0_sync_outbox(user_id, assistant_id, event_type)
    values (new.user_id, new.assistant_id, 'sync_namespace');
  end if;
  return new;
end;
$$;
revoke all on function private.enqueue_mem0_consent_change() from public, anon, authenticated;

drop trigger if exists assistant_memory_settings_enqueue_mem0 on public.assistant_memory_settings;
drop trigger if exists assistant_memory_settings_enqueue_mem0_update on public.assistant_memory_settings;
create trigger assistant_memory_settings_enqueue_mem0
  after insert on public.assistant_memory_settings
  for each row execute function private.enqueue_mem0_consent_change();
create trigger assistant_memory_settings_enqueue_mem0_update
  after update of enabled on public.assistant_memory_settings
  for each row execute function private.enqueue_mem0_consent_change();
