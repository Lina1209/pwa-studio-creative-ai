-- Owner-controlled emergency switches for paid AI operations.
create table if not exists public.studio_financial_controls (
  id boolean primary key default true check (id),
  paid_generation_enabled boolean not null default true,
  provider_enabled jsonb not null default '{"deepseek":true,"openai":true,"anthropic":true,"gemini":true}'::jsonb,
  updated_at timestamptz not null default now(),
  updated_by uuid references auth.users(id)
);
insert into public.studio_financial_controls(id) values (true) on conflict (id) do nothing;
alter table public.studio_financial_controls enable row level security;
revoke all on public.studio_financial_controls from public, anon, authenticated;
grant select on public.studio_financial_controls to service_role;
grant update on public.studio_financial_controls to service_role;

create table if not exists public.studio_financial_control_events (
  id bigint generated always as identity primary key,
  actor_user_id uuid not null references auth.users(id),
  action text not null check (action in ('global_switch_changed','provider_switches_changed')),
  previous_value jsonb not null,
  new_value jsonb not null,
  created_at timestamptz not null default now()
);
alter table public.studio_financial_control_events enable row level security;
revoke all on public.studio_financial_control_events from public, anon, authenticated;
grant select, insert on public.studio_financial_control_events to service_role;

create or replace function public.set_studio_financial_controls(
  p_actor_user_id uuid,
  p_paid_generation_enabled boolean default null,
  p_provider_enabled jsonb default null
)
returns setof public.studio_financial_controls
language plpgsql security invoker set search_path = ''
as $$
declare
  v_old public.studio_financial_controls%rowtype;
  v_new public.studio_financial_controls%rowtype;
begin
  if p_actor_user_id is null then raise exception 'actor_required'; end if;
  if p_provider_enabled is not null and (
    pg_catalog.jsonb_typeof(p_provider_enabled) <> 'object'
    or exists (select 1 from pg_catalog.jsonb_each(p_provider_enabled) e
               where e.key not in ('deepseek','openai','anthropic','gemini')
                  or pg_catalog.jsonb_typeof(e.value) <> 'boolean')
  ) then raise exception 'invalid_provider_switches'; end if;

  select * into v_old from public.studio_financial_controls where id = true for update;
  update public.studio_financial_controls
     set paid_generation_enabled = coalesce(p_paid_generation_enabled, paid_generation_enabled),
         provider_enabled = case when p_provider_enabled is null then provider_enabled else provider_enabled || p_provider_enabled end,
         updated_at = pg_catalog.now(), updated_by = p_actor_user_id
   where id = true returning * into v_new;

  if p_paid_generation_enabled is not null and
     p_paid_generation_enabled is distinct from v_old.paid_generation_enabled then
    insert into public.studio_financial_control_events(actor_user_id,action,previous_value,new_value)
    values (p_actor_user_id,'global_switch_changed',
      pg_catalog.jsonb_build_object('enabled',v_old.paid_generation_enabled),
      pg_catalog.jsonb_build_object('enabled',v_new.paid_generation_enabled));
  end if;
  if p_provider_enabled is not null and (v_new.provider_enabled is distinct from v_old.provider_enabled) then
    insert into public.studio_financial_control_events(actor_user_id,action,previous_value,new_value)
    values (p_actor_user_id,'provider_switches_changed',v_old.provider_enabled,v_new.provider_enabled);
  end if;
  return next v_new;
end;
$$;
revoke all on function public.set_studio_financial_controls(uuid,boolean,jsonb) from public,anon,authenticated;
grant execute on function public.set_studio_financial_controls(uuid,boolean,jsonb) to service_role;
