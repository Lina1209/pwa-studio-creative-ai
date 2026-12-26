-- Contract assertions for migration 0049. Run after applying the migration in a test database.
do $$
declare
  conversation_check text;
  sync_policy record;
begin
  select pg_get_constraintdef(oid) into conversation_check
  from pg_constraint
  where conrelid = 'public.assistant_conversations'::regclass
    and conname = 'assistant_conversations_assistant_id_check';

  if conversation_check is null
     or conversation_check not like '%katarina%'
     or conversation_check not like '%kati%'
     or conversation_check not like '%pixel%' then
    raise exception 'Katarina assistant namespace constraint is missing or incomplete';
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

  select qual, with_check into sync_policy
  from pg_policies
  where schemaname = 'public'
    and tablename = 'assistant_conversation_sync_settings'
    and policyname = 'Users manage own Katarina history sync settings';

  if sync_policy.qual is null or sync_policy.with_check is null
     or sync_policy.qual not like '%auth.uid()%user_id%'
     or sync_policy.with_check not like '%auth.uid()%user_id%' then
    raise exception 'Katarina sync settings owner policy is missing or incomplete';
  end if;

  if not has_table_privilege('authenticated', 'public.assistant_conversation_sync_settings', 'SELECT')
     or not has_table_privilege('authenticated', 'public.assistant_conversation_sync_settings', 'INSERT')
     or not has_table_privilege('authenticated', 'public.assistant_conversation_sync_settings', 'UPDATE') then
    raise exception 'Authenticated Data API grants are missing for Katarina sync settings';
  end if;
end;
$$;
