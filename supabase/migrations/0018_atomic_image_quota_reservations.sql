-- Atomic rolling 24-hour image-generation attempt reservations.
-- Reservations count failed provider attempts too, preventing concurrent quota bypass.
create table if not exists public.image_generation_quota_reservations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  reserved_at timestamptz not null default now()
);
create index if not exists image_generation_quota_reservations_owner_time_idx
  on public.image_generation_quota_reservations(owner_id, reserved_at desc);
alter table public.image_generation_quota_reservations enable row level security;
revoke all on public.image_generation_quota_reservations from anon, authenticated;
grant select, insert, delete on public.image_generation_quota_reservations to service_role;

create or replace function public.reserve_image_generation_slot(p_owner_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  recent_count integer;
begin
  if p_owner_id is null then
    raise exception 'owner_id_required';
  end if;
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_owner_id::text, 0));
  select count(*)::integer into recent_count
    from public.image_generation_quota_reservations
    where owner_id = p_owner_id
      and reserved_at > now() - interval '24 hours';
  if recent_count >= 5 then
    return false;
  end if;
  insert into public.image_generation_quota_reservations(owner_id) values (p_owner_id);
  return true;
end;
$$;
revoke all on function public.reserve_image_generation_slot(uuid) from public, anon, authenticated;
grant execute on function public.reserve_image_generation_slot(uuid) to service_role;
