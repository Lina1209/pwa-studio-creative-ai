-- Migration 0050: recognize PostgREST's active service_role for new sb_secret_* API keys.
-- The server uses a Supabase secret API key (not a legacy JWT service_role key).
-- PostgREST switches the active database role to service_role, but the legacy
-- request.jwt.claim.role setting is not guaranteed to be populated for sb_secret_*.
-- Keep owner matching mandatory for every non-service_role request.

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
  active_role text := coalesce(current_setting('role', true), '');
  jwt_role text := coalesce(current_setting('request.jwt.claim.role', true), '');
begin
  if active_role <> 'service_role'
     and jwt_role <> 'service_role'
     and auth.uid() is distinct from coalesce(new.user_id, old.user_id) then
    raise exception 'Assistant memory owner does not match the authenticated user.'
      using errcode = 'insufficient_privilege';
  end if;

  if tg_op = 'INSERT' then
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

revoke all on function private.enforce_assistant_memory_quota() from public, anon, authenticated;
