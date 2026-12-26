-- Migration 0049: opt-in, owner-isolated conversation sync for the separate Katarina app.
-- Repository-only until reviewed and explicitly applied to Supabase.
-- Existing Kati and Pixel histories remain unchanged.

alter table public.assistant_conversations
  drop constraint if exists assistant_conversations_assistant_id_check;

alter table public.assistant_conversations
  add constraint assistant_conversations_assistant_id_check
  check (assistant_id in ('kati', 'pixel', 'katarina'));

create index if not exists assistant_conversations_user_katarina_updated_idx
  on public.assistant_conversations(user_id, updated_at desc)
  where assistant_id = 'katarina';

create table if not exists public.assistant_conversation_sync_settings (
  user_id uuid not null references auth.users(id) on delete cascade,
  assistant_id text not null default 'katarina' check (assistant_id = 'katarina'),
  enabled boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  primary key (user_id, assistant_id)
);

alter table public.assistant_conversation_sync_settings enable row level security;

grant select, insert, update, delete
  on public.assistant_conversation_sync_settings to authenticated;

drop policy if exists "Users manage own Katarina history sync settings"
  on public.assistant_conversation_sync_settings;

create policy "Users manage own Katarina history sync settings"
  on public.assistant_conversation_sync_settings
  for all to authenticated
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

comment on table public.assistant_conversation_sync_settings is
  'Explicit per-user opt-in for cross-device conversation history sync in the separate Katarina app.';
