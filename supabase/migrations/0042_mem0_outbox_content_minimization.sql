-- Remove duplicated note content from the private sync queue. The gateway reads
-- canonical notes only after validating the claimed event through migration 0041.
create or replace function private.enqueue_mem0_note_change()
returns trigger language plpgsql security definer
set search_path = pg_catalog, public, private
as $mem0_minimize$
declare
  row_user uuid;
  row_assistant text;
  row_id uuid;
  consent boolean;
  consent_version bigint;
begin
  if tg_op = 'DELETE' then
    row_user := old.user_id;
    row_assistant := old.assistant_id;
    row_id := old.id;
  else
    row_user := new.user_id;
    row_assistant := new.assistant_id;
    row_id := new.id;
  end if;

  select enabled, mem0_consent_version into consent, consent_version
    from public.assistant_memory_settings
   where user_id=row_user and assistant_id=row_assistant;

  if tg_op = 'DELETE' then
    insert into private.mem0_sync_outbox(user_id,assistant_id,event_type,source_note_id,payload)
    values(row_user,row_assistant,'delete_note',row_id,
      jsonb_build_object('consent_version',coalesce(consent_version,0)));
    return old;
  elsif consent is true then
    insert into private.mem0_sync_outbox(user_id,assistant_id,event_type,source_note_id,payload)
    values(row_user,row_assistant,'upsert_note',row_id,
      jsonb_build_object('consent_version',coalesce(consent_version,0)));
  end if;
  return new;
end;
$mem0_minimize$;
revoke all on function private.enqueue_mem0_note_change() from public, anon, authenticated;

-- Scrub historical queue payloads too; canonical assistant_memories remains the source of truth.
update private.mem0_sync_outbox
   set payload=payload-'content'-'category'
 where payload ? 'content' or payload ? 'category';
