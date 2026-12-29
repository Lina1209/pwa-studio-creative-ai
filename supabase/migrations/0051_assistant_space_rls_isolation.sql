-- Migration 0051: restrict browser-visible PWA assistant spaces to Kati and Pixel.
-- Historical Katarina and finance-auditor records remain untouched and backend-only.
-- This is forward-only policy hardening; no rows are deleted or migrated.

drop policy if exists "Users read own assistant memory settings" on public.assistant_memory_settings;
create policy "Users read own assistant memory settings"
  on public.assistant_memory_settings
  for select
  to authenticated
  using (
    (select auth.uid()) = user_id
    and assistant_id in ('kati', 'pixel')
  );

drop policy if exists "Users read enabled assistant memories" on public.assistant_memories;
create policy "Users read enabled assistant memories"
  on public.assistant_memories
  for select
  to authenticated
  using (
    (select auth.uid()) = user_id
    and assistant_id in ('kati', 'pixel')
    and exists (
      select 1
      from public.assistant_memory_settings s
      where s.user_id = assistant_memories.user_id
        and s.assistant_id = assistant_memories.assistant_id
        and s.enabled = true
    )
  );

drop policy if exists "Users manage own assistant conversations" on public.assistant_conversations;
create policy "Users manage own assistant conversations"
  on public.assistant_conversations
  for all
  to authenticated
  using (
    auth.uid() = user_id
    and assistant_id in ('kati', 'pixel')
  )
  with check (
    auth.uid() = user_id
    and assistant_id in ('kati', 'pixel')
  );

drop policy if exists "Users manage own assistant messages" on public.assistant_messages;
create policy "Users manage own assistant messages"
  on public.assistant_messages
  for all
  to authenticated
  using (
    auth.uid() = user_id
    and exists (
      select 1
      from public.assistant_conversations c
      where c.id = assistant_messages.conversation_id
        and c.user_id = auth.uid()
        and c.assistant_id in ('kati', 'pixel')
    )
  )
  with check (
    auth.uid() = user_id
    and exists (
      select 1
      from public.assistant_conversations c
      where c.id = assistant_messages.conversation_id
        and c.user_id = auth.uid()
        and c.assistant_id in ('kati', 'pixel')
    )
  );
