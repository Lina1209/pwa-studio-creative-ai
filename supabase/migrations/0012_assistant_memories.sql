-- Kati explicit user-controlled memory. This migration is a proposal until reviewed and applied.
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
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

-- Serialize writes per user so concurrent requests cannot bypass count/size quotas.
create or replace function public.enforce_assistant_memory_quota()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
declare
  existing_count integer;
  existing_chars integer;
begin
  -- A memory row belongs permanently to the account that created it.
  -- RLS already prevents cross-account updates for ordinary users; this
  -- database invariant also protects against privileged/API mistakes.
  if tg_op = 'UPDATE' and new.user_id is distinct from old.user_id then
    raise exception 'Assistant memory ownership cannot be changed.'
      using errcode = 'insufficient_privilege';
  end if;

  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended(new.user_id::text, 0)
  );

  select count(*)::integer, coalesce(sum(pg_catalog.char_length(content)), 0)::integer
    into existing_count, existing_chars
    from public.assistant_memories
    where user_id = new.user_id
      and id <> coalesce(new.id, '00000000-0000-0000-0000-000000000000'::uuid);

  if existing_count + 1 > 30 then
    raise exception 'A maximum of 30 saved memory notes is allowed per account.'
      using errcode = 'check_violation';
  end if;

  if existing_chars + pg_catalog.char_length(new.content) > 6000 then
    raise exception 'Saved memory exceeds the 6000-character account limit.'
      using errcode = 'check_violation';
  end if;

  new.updated_at := pg_catalog.now();
  return new;
end;
$$;

drop trigger if exists assistant_memories_enforce_quota on public.assistant_memories;
create trigger assistant_memories_enforce_quota
  before insert or update of user_id, content, category
  on public.assistant_memories
  for each row execute function public.enforce_assistant_memory_quota();

-- Trigger execution does not require callers to invoke this function directly.
-- Remove default PUBLIC execution and keep the trigger implementation private.
revoke all on function public.enforce_assistant_memory_quota() from public;
revoke all on function public.enforce_assistant_memory_quota() from anon;
revoke all on function public.enforce_assistant_memory_quota() from authenticated;
