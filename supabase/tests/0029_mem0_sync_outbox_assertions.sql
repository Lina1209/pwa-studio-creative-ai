-- Minimal disposable PostgreSQL contract test for the Mem0 outbox migration.
do $ begin\n  if not exists (select 1 from pg_roles where rolname='anon') then create role anon nologin; end if;\n  if not exists (select 1 from pg_roles where rolname='authenticated') then create role authenticated nologin; end if;\n  if not exists (select 1 from pg_roles where rolname='service_role') then create role service_role nologin; end if;\nend $;\ncreate schema if not exists private;
create table public.assistant_memory_settings (
  user_id uuid not null,
  assistant_id text not null,
  enabled boolean not null default false,
  primary key(user_id, assistant_id)
);
create table public.assistant_memories (
  id uuid primary key,
  user_id uuid not null,
  assistant_id text not null,
  category text not null,
  content text not null
);
\i supabase/migrations/20261209000200_mem0_sync_outbox.sql

do $$
declare
  u uuid := '12345678-1234-4234-8234-123456789abc';
  n uuid := 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
  c integer;
begin
  insert into public.assistant_memory_settings(user_id, assistant_id, enabled)
  values (u, 'kati', true);

  insert into public.assistant_memories(id,user_id,assistant_id,category,content)
  values (n,u,'kati','project','Kati project context');
  select count(*) into c from private.mem0_sync_outbox
    where user_id=u and assistant_id='kati' and event_type='upsert_note' and source_note_id=n;
  if c <> 1 then raise exception 'note insert did not enqueue one upsert'; end if;

  update public.assistant_memories set content='Updated Kati context' where id=n;
  select count(*) into c from private.mem0_sync_outbox
    where user_id=u and assistant_id='kati' and event_type='upsert_note' and source_note_id=n;
  if c <> 2 then raise exception 'note update did not enqueue a second upsert'; end if;

  delete from public.assistant_memories where id=n;
  select count(*) into c from private.mem0_sync_outbox
    where user_id=u and assistant_id='kati' and event_type='delete_note' and source_note_id=n;
  if c <> 1 then raise exception 'note delete did not enqueue targeted delete'; end if;

  update public.assistant_memory_settings set enabled=false
    where user_id=u and assistant_id='kati';
  select count(*) into c from private.mem0_sync_outbox
    where user_id=u and assistant_id='kati' and event_type='delete_namespace';
  if c <> 1 then raise exception 'consent off did not enqueue namespace deletion'; end if;

  update public.assistant_memory_settings set enabled=true
    where user_id=u and assistant_id='kati';
  select count(*) into c from private.mem0_sync_outbox
    where user_id=u and assistant_id='kati' and event_type='sync_namespace';
  if c <> 1 then raise exception 'consent on did not enqueue namespace rebuild'; end if;

  if exists (
    select 1 from private.mem0_sync_outbox
    where assistant_id <> 'kati' and user_id=u
  ) then raise exception 'outbox event crossed assistant namespace'; end if;
end $$;
