-- PWA Studio: make each moderation mutation and its audit record atomic.
-- These SECURITY DEFINER RPCs are callable only by the trusted server role.

create or replace function public.moderation_review_report(
  p_report_id uuid,
  p_moderator_id uuid,
  p_status text,
  p_moderator_note text
) returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_report public.user_reports%rowtype;
begin
  if p_report_id is null or p_moderator_id is null
     or p_status is null
     or p_status not in ('reviewing', 'resolved', 'rejected')
     or (p_moderator_note is not null and char_length(p_moderator_note) > 2000) then
    raise exception 'Invalid report review parameters';
  end if;

  update public.user_reports
     set status = p_status,
         moderator_note = p_moderator_note,
         reviewed_by = p_moderator_id,
         reviewed_at = now(),
         updated_at = now()
   where id = p_report_id
   returning * into v_report;

  if not found then
    return null;
  end if;

  insert into public.admin_audit_log(
    actor_user_id, action, target_user_id, entity_type, entity_id, metadata
  ) values (
    p_moderator_id,
    'report.reviewed',
    v_report.reported_user_id,
    'report',
    v_report.id::text,
    jsonb_build_object('status', p_status)
  );

  return to_jsonb(v_report);
end;
$$;

create or replace function public.moderation_create_suspension(
  p_user_id uuid,
  p_moderator_id uuid,
  p_reason text,
  p_scope text,
  p_expires_at timestamptz
) returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_suspension public.user_suspensions%rowtype;
begin
  if p_user_id is null or p_moderator_id is null
     or p_reason is null or char_length(p_reason) not between 5 and 1000
     or p_scope is null or p_scope not in ('platform', 'assistant', 'community') then
    raise exception 'Invalid suspension parameters';
  end if;

  insert into public.user_suspensions(
    user_id, reason, scope, created_by, expires_at
  ) values (
    p_user_id, p_reason, p_scope, p_moderator_id, p_expires_at
  )
  returning * into v_suspension;

  insert into public.admin_audit_log(
    actor_user_id, action, target_user_id, entity_type, entity_id, metadata
  ) values (
    p_moderator_id,
    'user.suspended',
    p_user_id,
    'suspension',
    v_suspension.id::text,
    jsonb_build_object('scope', p_scope, 'expires_at', p_expires_at)
  );

  return to_jsonb(v_suspension);
end;
$$;

create or replace function public.moderation_revoke_suspension(
  p_suspension_id uuid,
  p_moderator_id uuid
) returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_suspension public.user_suspensions%rowtype;
begin
  if p_suspension_id is null or p_moderator_id is null then
    raise exception 'Invalid suspension revocation parameters';
  end if;

  update public.user_suspensions
     set revoked_at = now(),
         revoked_by = p_moderator_id
   where id = p_suspension_id
     and revoked_at is null
   returning * into v_suspension;

  if not found then
    return null;
  end if;

  insert into public.admin_audit_log(
    actor_user_id, action, target_user_id, entity_type, entity_id, metadata
  ) values (
    p_moderator_id,
    'user.suspension_revoked',
    v_suspension.user_id,
    'suspension',
    v_suspension.id::text,
    jsonb_build_object('scope', v_suspension.scope)
  );

  return jsonb_build_object(
    'id', v_suspension.id,
    'user_id', v_suspension.user_id,
    'scope', v_suspension.scope,
    'revoked_at', v_suspension.revoked_at
  );
end;
$$;

revoke all on function public.moderation_review_report(uuid, uuid, text, text)
  from public, anon, authenticated;
revoke all on function public.moderation_create_suspension(uuid, uuid, text, text, timestamptz)
  from public, anon, authenticated;
revoke all on function public.moderation_revoke_suspension(uuid, uuid)
  from public, anon, authenticated;

grant execute on function public.moderation_review_report(uuid, uuid, text, text)
  to service_role;
grant execute on function public.moderation_create_suspension(uuid, uuid, text, text, timestamptz)
  to service_role;
grant execute on function public.moderation_revoke_suspension(uuid, uuid)
  to service_role;
