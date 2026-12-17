-- Keep Kati and Pixel conversation histories in separate assistant spaces.
-- Existing conversations default to Kati; new Pixel conversations are explicitly tagged.

alter table public.assistant_conversations
  add column if not exists assistant_id text not null default 'kati';

do $$
begin
  if not exists (
    select 1 from pg_constraint
     where conrelid = 'public.assistant_conversations'::regclass
       and conname = 'assistant_conversations_assistant_id_check'
  ) then
    alter table public.assistant_conversations
      add constraint assistant_conversations_assistant_id_check
      check (assistant_id in ('kati', 'pixel'));
  end if;
end;
$$;

create index if not exists assistant_conversations_user_space_updated_idx
  on public.assistant_conversations(user_id, assistant_id, updated_at desc);

create or replace function public.prevent_assistant_conversation_space_change()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if new.assistant_id is distinct from old.assistant_id then
    raise exception 'assistant_conversation_space_immutable';
  end if;
  return new;
end;
$$;

revoke all on function public.prevent_assistant_conversation_space_change() from public, anon, authenticated;

drop trigger if exists assistant_conversation_space_immutable on public.assistant_conversations;
create trigger assistant_conversation_space_immutable
  before update of assistant_id on public.assistant_conversations
  for each row execute function public.prevent_assistant_conversation_space_change();
