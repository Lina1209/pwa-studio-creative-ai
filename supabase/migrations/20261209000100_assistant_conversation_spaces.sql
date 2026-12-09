-- Persistent assistant conversation namespaces. Pixel history is server-managed;
-- existing browser history remains limited to Kati.
alter table public.assistant_conversations
  add column if not exists assistant_id text not null default 'kati';

alter table public.assistant_conversations
  drop constraint if exists assistant_conversations_assistant_id_check;
alter table public.assistant_conversations
  add constraint assistant_conversations_assistant_id_check
  check (assistant_id in ('kati','pixel','finance_auditor'));

create index if not exists assistant_conversations_owner_space_updated_idx
  on public.assistant_conversations(user_id, assistant_id, updated_at desc);

-- The browser's legacy conversation UI is Kati-only. Pixel/finance history
-- must go through authenticated backend routes which derive user_id from JWT.
drop policy if exists "Users manage own assistant conversations" on public.assistant_conversations;
create policy "Users manage own Kati conversations" on public.assistant_conversations
  for all to authenticated
  using (auth.uid() = user_id and assistant_id = 'kati')
  with check (auth.uid() = user_id and assistant_id = 'kati');

drop policy if exists "Users manage own assistant messages" on public.assistant_messages;
create policy "Users manage own Kati assistant messages" on public.assistant_messages
  for all to authenticated
  using (
    auth.uid() = user_id
    and exists (
      select 1 from public.assistant_conversations c
      where c.id = conversation_id and c.user_id = auth.uid()
        and c.assistant_id = 'kati'
    )
  )
  with check (
    auth.uid() = user_id
    and exists (
      select 1 from public.assistant_conversations c
      where c.id = conversation_id and c.user_id = auth.uid()
        and c.assistant_id = 'kati'
    )
  );
