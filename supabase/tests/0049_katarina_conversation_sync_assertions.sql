-- Contract assertions for migration 0049. Run after applying the migration in a test database.
do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.assistant_conversations'::regclass
      and conname = 'assistant_conversations_assistant_id_check'
  ) then
    raise exception 'Katarina assistant namespace constraint is missing';
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.assistant_conversation_sync_settings'::regclass
      and conname = 'assistant_conversation_sync_settings_assistant_id_check'
  ) then
    raise exception 'Katarina sync settings namespace constraint is missing';
  end if;

  if not exists (
    select 1 from pg_class
    where oid = 'public.assistant_conversation_sync_settings'::regclass
      and relrowsecurity
  ) then
    raise exception 'Katarina sync settings RLS is not enabled';
  end if;

  if not exists (
    select 1 from pg_policies
    where schemaname = 'public'
      and tablename = 'assistant_conversation_sync_settings'
      and policyname = 'Users manage own Katarina history sync settings'
  ) then
    raise exception 'Katarina sync settings owner policy is missing';
  end if;
end;
$$;
