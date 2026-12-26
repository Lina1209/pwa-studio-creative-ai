-- Migration 0049: allow Katarina conversations in their own immutable assistant space.
-- Apply only after review and before setting KATARINA_ASSISTANT_ENABLED=true.
-- Existing Kati and Pixel conversations are not moved or modified.

alter table public.assistant_conversations
  drop constraint if exists assistant_conversations_assistant_id_check;

alter table public.assistant_conversations
  add constraint assistant_conversations_assistant_id_check
  check (assistant_id in ('kati', 'pixel', 'katarina'));

create index if not exists assistant_conversations_user_katarina_updated_idx
  on public.assistant_conversations(user_id, updated_at desc)
  where assistant_id = 'katarina';
