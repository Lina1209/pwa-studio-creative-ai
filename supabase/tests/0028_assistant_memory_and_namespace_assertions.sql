-- Disposable PostgreSQL assertions for isolated assistant memory and conversation spaces.
begin;
-- Seed auth.users as the database owner before switching to the restricted API role.
insert into auth.users (id, raw_user_meta_data)
values ('10000000-0000-0000-0000-000000000002', '{}'::jsonb)
on conflict (id) do nothing;
set local role service_role;
select set_config('request.jwt.claim.role', 'service_role', true);
insert into public.assistant_memory_settings (user_id, assistant_id, enabled)
values ('10000000-0000-0000-0000-000000000002', 'kati', false)
on conflict (user_id, assistant_id) do update set enabled = false;
insert into public.assistant_memories (user_id, assistant_id, content, category)
select '10000000-0000-0000-0000-000000000002', 'kati', 'x', 'other'
from generate_series(1, 30);
do $$
begin
  begin
    insert into public.assistant_memories (user_id, assistant_id, content, category)
    values ('10000000-0000-0000-0000-000000000002', 'kati', 'overflow', 'other');
    raise exception 'Expected the 31st memory note to be rejected';
  exception when check_violation then null;
  end;
end;
$$;
update public.assistant_memory_settings set enabled = true
where user_id = '10000000-0000-0000-0000-000000000002' and assistant_id = 'kati';
reset role;
select set_config('request.jwt.claim.sub', '10000000-0000-0000-0000-000000000002', true);
select set_config('request.jwt.claim.role', 'authenticated', true);
set local role authenticated;
do $$
declare visible_notes integer;
begin
  select count(*) into visible_notes from public.assistant_memories
  where user_id = '10000000-0000-0000-0000-000000000002' and assistant_id = 'kati';
  if visible_notes <> 30 then
    raise exception 'Expected 30 opted-in Kati notes, got %', visible_notes;
  end if;
  if exists (
    select 1
    from pg_catalog.pg_class as quota_table
    join pg_catalog.pg_namespace as quota_schema
      on quota_schema.oid = quota_table.relnamespace
    where quota_schema.nspname = 'private'
      and quota_table.relname = 'assistant_memory_quotas'
      and has_table_privilege(current_user, quota_table.oid, 'SELECT')
  ) then
    raise exception 'Authenticated role must not read private memory quota ledger';
  end if;
end;
$$;
insert into public.assistant_conversations (user_id, title, assistant_id)
values ('10000000-0000-0000-0000-000000000002', 'Kati namespace smoke test', 'kati');
do $$
begin
  begin
    insert into public.assistant_conversations (user_id, title, assistant_id)
    values ('10000000-0000-0000-0000-000000000002', 'Pixel must be backend-only', 'pixel');
    raise exception 'Authenticated browser role unexpectedly created a Pixel conversation';
  exception when insufficient_privilege then null;
  end;
end;
$$;
do $$
declare kati_rows integer;
begin
  select count(*) into kati_rows from public.assistant_conversations
  where user_id = '10000000-0000-0000-0000-000000000002' and assistant_id = 'kati';
  if kati_rows <> 1 then
    raise exception 'Expected exactly one browser-visible Kati conversation, got %', kati_rows;
  end if;
end;
$$;
rollback;
