-- Migration 0044: explicitly consented, isolated memory spaces for Kati, Pixel and Finance Guardian.
-- Ported onto current main after migration 0043. Repository-only until separately reviewed;
-- do not apply to production without the complete release checklist.

create table if not exists public.assistant_memory_settings (
  user_id uuid not null references auth.users(id) on delete cascade,
  assistant_id text not null check (assistant_id in ('kati','pixel','finance_auditor')),
  enabled boolean not null default false,
  updated_at timestamptz not null default now(),
  primary key (user_id, assistant_id)
);

create table if not exists public.assistant_memories (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  assistant_id text not null check (assistant_id in ('kati','pixel','finance_auditor')),
  content text not null check (char_length(content) between 1 and 300),
  category text not null check (category in ('project','workflow','preference','other')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists assistant_memories_owner_space_updated_idx
  on public.assistant_memories(user_id, assistant_id, updated_at desc);

alter table public.assistant_memory_settings enable row level security;
alter table public.assistant_memories enable row level security;

revoke all on public.assistant_memory_settings from anon, authenticated;
revoke all on public.assistant_memories from anon, authenticated;
grant select on public.assistant_memory_settings to authenticated;
grant select on public.assistant_memories to authenticated;
grant all on public.assistant_memory_settings, public.assistant_memories to service_role;

drop policy if exists "Users read own assistant memory settings" on public.assistant_memory_settings;
create policy "Users read own assistant memory settings"
  on public.assistant_memory_settings for select to authenticated
  using ((select auth.uid()) = user_id and assistant_id <> 'finance_auditor');

drop policy if exists "Users read enabled assistant memories" on public.assistant_memories;
create policy "Users read enabled assistant memories"
  on public.assistant_memories for select to authenticated
  using (
    (select auth.uid()) = user_id
    and assistant_id <> 'finance_auditor'
    and exists (
      select 1 from public.assistant_memory_settings s
      where s.user_id = assistant_memories.user_id
        and s.assistant_id = assistant_memories.assistant_id
        and s.enabled = true
    )
  );

-- Private quota ledger: each user has an independent 30-note / 6,000-char budget
-- for each assistant, so one assistant cannot consume another assistant's quota.
create schema if not exists private;
revoke all on schema private from public, anon, authenticated;

create table if not exists private.assistant_memory_quotas (
  user_id uuid not null,
  assistant_id text not null check (assistant_id in ('kati','pixel','finance_auditor')),
  note_count integer not null default 0 check (note_count between 0 and 30),
  total_chars integer not null default 0 check (total_chars between 0 and 6000),
  primary key (user_id, assistant_id),
  check ((note_count = 0) = (total_chars = 0))
);
revoke all on table private.assistant_memory_quotas from public, anon, authenticated;
grant usage on schema private to service_role;
grant all on table private.assistant_memory_quotas to service_role;

insert into private.assistant_memory_quotas (user_id, assistant_id, note_count, total_chars)
select user_id, assistant_id, count(*)::integer, sum(char_length(content))::integer
from public.assistant_memories
group by user_id, assistant_id
on conflict (user_id, assistant_id) do update
set note_count = excluded.note_count, total_chars = excluded.total_chars;

create or replace function private.enforce_assistant_memory_quota()
returns trigger
language plpgsql
security definer
set search_path = pg_catalog
as $$
declare
  changed_user_id uuid;
  char_delta integer;
  consent_enabled boolean;
begin
  -- Browser JWT writes must be owner-bound. The server API may use service_role
  -- only after its bearer token has been verified and user_id derived server-side.
  if coalesce(current_setting('request.jwt.claim.role', true), '') <> 'service_role'
     and auth.uid() is distinct from coalesce(new.user_id, old.user_id) then
    raise exception 'Assistant memory owner does not match the authenticated user.'
      using errcode = 'insufficient_privilege';
  end if;

  if tg_op = 'INSERT' then
    -- Serialize note creation against consent changes. If opt-out wins the
    -- settings-row lock, the insert observes disabled consent and is rejected.
    select enabled into consent_enabled
      from public.assistant_memory_settings
     where user_id = new.user_id and assistant_id = new.assistant_id
     for update;
    if not coalesce(consent_enabled, false) then
      raise exception 'Explicit assistant memory consent is required before adding notes.'
        using errcode = 'insufficient_privilege';
    end if;

    insert into private.assistant_memory_quotas as quota
      (user_id, assistant_id, note_count, total_chars)
    values (new.user_id, new.assistant_id, 1, char_length(new.content))
    on conflict (user_id, assistant_id) do update
      set note_count = quota.note_count + 1,
          total_chars = quota.total_chars + excluded.total_chars
      where quota.note_count < 30
        and quota.total_chars + excluded.total_chars <= 6000
    returning user_id into changed_user_id;
    if changed_user_id is null then
      raise exception 'Assistant memory quota exceeded (30 notes / 6000 characters per assistant).'
        using errcode = 'check_violation';
    end if;
    new.updated_at := now();
    return new;

  elsif tg_op = 'UPDATE' then
    if new.user_id is distinct from old.user_id or new.assistant_id is distinct from old.assistant_id then
      raise exception 'Assistant memory ownership and assistant space cannot be changed.'
        using errcode = 'insufficient_privilege';
    end if;
    char_delta := char_length(new.content) - char_length(old.content);
    update private.assistant_memory_quotas
       set total_chars = total_chars + char_delta
     where user_id = old.user_id and assistant_id = old.assistant_id
       and note_count between 1 and 30 and total_chars + char_delta between 0 and 6000
    returning user_id into changed_user_id;
    if changed_user_id is null then
      raise exception 'Assistant memory quota ledger is missing or the character limit would be exceeded.'
        using errcode = 'check_violation';
    end if;
    new.updated_at := now();
    return new;

  elsif tg_op = 'DELETE' then
    update private.assistant_memory_quotas
       set note_count = note_count - 1,
           total_chars = total_chars - char_length(old.content)
     where user_id = old.user_id and assistant_id = old.assistant_id
       and note_count >= 1 and total_chars >= char_length(old.content)
    returning user_id into changed_user_id;
    if changed_user_id is null then
      raise exception 'Assistant memory quota ledger is inconsistent.'
        using errcode = 'check_violation';
    end if;
    delete from private.assistant_memory_quotas
     where user_id = old.user_id and assistant_id = old.assistant_id and note_count = 0;
    return old;
  end if;
  raise exception 'Unsupported assistant memory operation: %', tg_op;
end;
$$;

drop trigger if exists assistant_memories_enforce_quota on public.assistant_memories;
create trigger assistant_memories_enforce_quota
  before insert or update of user_id, assistant_id, content or delete
  on public.assistant_memories
  for each row execute function private.enforce_assistant_memory_quota();
revoke all on function private.enforce_assistant_memory_quota() from public, anon, authenticated;
