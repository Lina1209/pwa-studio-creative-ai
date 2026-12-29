-- Verify authenticated browser users can access only Kati and Pixel spaces.
-- Historical Katarina and finance-auditor records are retained but invisible.
begin;

insert into auth.users(id) values ('10000000-0000-0000-0000-000000000093')
on conflict (id) do nothing;

set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);

insert into public.assistant_memory_settings(user_id, assistant_id, enabled)
values
  ('10000000-0000-0000-0000-000000000093', 'kati', true),
  ('10000000-0000-0000-0000-000000000093', 'pixel', true),
  ('10000000-0000-0000-0000-000000000093', 'katarina', true),
  ('10000000-0000-0000-0000-000000000093', 'finance_auditor', true)
on conflict (user_id, assistant_id) do update set enabled = excluded.enabled;

insert into public.assistant_memories(user_id, assistant_id, category, content)
values
  ('10000000-0000-0000-0000-000000000093', 'kati', 'project', 'Kati RLS fixture'),
  ('10000000-0000-0000-0000-000000000093', 'pixel', 'workflow', 'Pixel RLS fixture'),
  ('10000000-0000-0000-0000-000000000093', 'katarina', 'project', 'Katarina RLS fixture'),
  ('10000000-0000-0000-0000-000000000093', 'finance_auditor', 'workflow', 'Finance RLS fixture');

-- The minimal CI Supabase bootstrap grants memory writes to service_role,
-- but conversation fixture setup must run as the database owner.
reset role;
set local role postgres;

insert into public.assistant_conversations(user_id, title, assistant_id)
values
  ('10000000-0000-0000-0000-000000000093', 'Kati RLS fixture', 'kati'),
  ('10000000-0000-0000-0000-000000000093', 'Pixel RLS fixture', 'pixel'),
  ('10000000-0000-0000-0000-000000000093', 'Katarina RLS fixture', 'katarina');

insert into public.assistant_messages(conversation_id, user_id, role, content)
select c.id, c.user_id, 'user', 'RLS fixture message'
from public.assistant_conversations c
where c.user_id = '10000000-0000-0000-0000-000000000093';

reset role;
set local role authenticated;
select set_config('request.jwt.claim.sub', '10000000-0000-0000-0000-000000000093', true);
select set_config('request.jwt.claim.role', 'authenticated', true);

do $$
declare
  settings_count integer;
  memory_count integer;
  conversation_count integer;
  message_count integer;
  unexpected_count integer;
begin
  select count(*) into settings_count
  from public.assistant_memory_settings
  where user_id = '10000000-0000-0000-0000-000000000093';

  select count(*) into memory_count
  from public.assistant_memories
  where user_id = '10000000-0000-0000-0000-000000000093';

  select count(*) into conversation_count
  from public.assistant_conversations
  where user_id = '10000000-0000-0000-0000-000000000093';

  select count(*) into message_count
  from public.assistant_messages
  where user_id = '10000000-0000-0000-0000-000000000093';

  if settings_count <> 2 or memory_count <> 2
     or conversation_count <> 2 or message_count <> 2 then
    raise exception 'assistant_rls_space_isolation_failed: settings %, memories %, conversations %, messages %',
      settings_count, memory_count, conversation_count, message_count;
  end if;

  select count(*) into unexpected_count
  from public.assistant_memory_settings
  where user_id = '10000000-0000-0000-0000-000000000093'
    and assistant_id not in ('kati', 'pixel');
  if unexpected_count <> 0 then
    raise exception 'non_pwa_memory_settings_visible_to_authenticated_user';
  end if;

  select count(*) into unexpected_count
  from public.assistant_memories
  where user_id = '10000000-0000-0000-0000-000000000093'
    and assistant_id not in ('kati', 'pixel');
  if unexpected_count <> 0 then
    raise exception 'non_pwa_memory_visible_to_authenticated_user';
  end if;

  select count(*) into unexpected_count
  from public.assistant_conversations
  where user_id = '10000000-0000-0000-0000-000000000093'
    and assistant_id not in ('kati', 'pixel');
  if unexpected_count <> 0 then
    raise exception 'non_pwa_conversation_visible_to_authenticated_user';
  end if;
end;
$$;

rollback;
