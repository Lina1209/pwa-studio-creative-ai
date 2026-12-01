-- Kati explicit user-controlled memory.
-- Repository proposal only: do not apply to production without the release checklist.

create table if not exists public.assistant_memories (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  content text not null check (char_length(content) between 1 and 300),
  category text not null check (category in ('project','workflow','preference','other')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists assistant_memories_user_updated_idx
  on public.assistant_memories(user_id, updated_at desc);

alter table public.assistant_memories enable row level security;
grant select, insert, update, delete on public.assistant_memories to authenticated;

drop policy if exists "Users manage own assistant memories" on public.assistant_memories;
create policy "Users manage own assistant memories" on public.assistant_memories
  for all to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id);

-- The quota ledger is deliberately outside exposed schemas and has no browser grants.
-- Its row is the serialization point for all quota changes belonging to one user.
create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

create table if not exists private.assistant_memory_quotas (
  user_id uuid primary key,
  note_count integer not null default 0 check (note_count between 0 and 30),
  total_chars integer not null default 0 check (total_chars between 0 and 6000),
  constraint assistant_memory_quotas_empty_consistency
    check ((note_count = 0) = (total_chars = 0))
);

revoke all on table private.assistant_memory_quotas from public, anon, authenticated;

-- Rebuild counters from rows before enabling the trigger. This also makes a
-- partially completed, manually retried setup self-reconciling.
insert into private.assistant_memory_quotas (user_id, note_count, total_chars)
select user_id, count(*)::integer, sum(char_length(content))::integer
from public.assistant_memories
group by user_id
on conflict (user_id) do update
set note_count = excluded.note_count,
    total_chars = excluded.total_chars;

create or replace function private.enforce_assistant_memory_quota()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog
as $$
declare
  changed_user_id uuid;
  char_delta integer;
begin
  if tg_op = 'INSERT' then
    -- Browser writes must be bound to the authenticated JWT subject.
    if auth.uid() is distinct from new.user_id then
      raise exception 'Assistant memory owner does not match the authenticated user.'
        using errcode = 'insufficient_privilege';
    end if;

    -- ON CONFLICT locks and updates the single per-user ledger row atomically.
    -- Its WHERE condition is re-evaluated against the latest locked row after waits.
    insert into private.assistant_memory_quotas as quota
      (user_id, note_count, total_chars)
    values (new.user_id, 1, char_length(new.content))
    on conflict (user_id) do update
      set note_count = quota.note_count + 1,
          total_chars = quota.total_chars + excluded.total_chars
      where quota.note_count < 30
        and quota.total_chars + excluded.total_chars <= 6000
    returning user_id into changed_user_id;

    if changed_user_id is null then
      raise exception 'Saved memory quota exceeded (maximum 30 notes and 6000 characters).'
        using errcode = 'check_violation';
    end if;

    new.updated_at := now();
    return new;

  elsif tg_op = 'UPDATE' then
    if auth.uid() is distinct from old.user_id
       or auth.uid() is distinct from new.user_id then
      raise exception 'Assistant memory owner does not match the authenticated user.'
        using errcode = 'insufficient_privilege';
    end if;

    if new.user_id is distinct from old.user_id then
      raise exception 'Assistant memory ownership cannot be changed.'
        using errcode = 'insufficient_privilege';
    end if;

    char_delta := char_length(new.content) - char_length(old.content);

    update private.assistant_memory_quotas
       set total_chars = total_chars + char_delta
     where user_id = old.user_id
       and note_count between 1 and 30
       and total_chars + char_delta between 0 and 6000
    returning user_id into changed_user_id;

    if changed_user_id is null then
      raise exception 'Saved memory quota ledger is missing or the 6000-character limit would be exceeded.'
        using errcode = 'check_violation';
    end if;

    new.updated_at := now();
    return new;

  elsif tg_op = 'DELETE' then
    -- DELETE also runs during auth.users ON DELETE CASCADE, when auth.uid() is null.
    update private.assistant_memory_quotas
       set note_count = note_count - 1,
           total_chars = total_chars - char_length(old.content)
     where user_id = old.user_id
       and note_count >= 1
       and total_chars >= char_length(old.content)
    returning user_id into changed_user_id;

    if changed_user_id is null then
      raise exception 'Saved memory quota ledger is inconsistent.'
        using errcode = 'check_violation';
    end if;

    delete from private.assistant_memory_quotas
     where user_id = old.user_id and note_count = 0;
    return old;
  end if;

  raise exception 'Unsupported assistant memory operation: %', tg_op;
end;
$$;

drop trigger if exists assistant_memories_enforce_quota on public.assistant_memories;
create trigger assistant_memories_enforce_quota
  before insert or update of user_id, content, category or delete
  on public.assistant_memories
  for each row execute function private.enforce_assistant_memory_quota();

-- The function is trigger-only: no direct RPC execution by browser roles.
revoke all on function private.enforce_assistant_memory_quota() from public, anon, authenticated;
