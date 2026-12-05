-- Append-only snapshots of canonical character profile revisions.
-- A revision is captured transactionally before the canonical row is updated.

create table if not exists public.character_library_versions (
  id bigint generated always as identity primary key,
  character_id uuid not null,
  owner_id uuid not null references auth.users(id) on delete cascade,
  version integer not null check (version > 0),
  snapshot jsonb not null,
  created_at timestamptz not null default now(),
  constraint character_library_versions_character_version_uidx unique (character_id, version),
  constraint character_library_versions_character_owner_fkey
    foreign key (character_id, owner_id)
    references public.character_library(id, owner_id)
    on delete cascade
);

create index if not exists character_library_versions_owner_character_idx
  on public.character_library_versions(owner_id, character_id, version desc);

alter table public.character_library_versions enable row level security;
grant select on public.character_library_versions to authenticated;
drop policy if exists "Users read own character history" on public.character_library_versions;
create policy "Users read own character history" on public.character_library_versions
  for select to authenticated
  using (auth.uid() = owner_id);

revoke insert, update, delete, truncate on public.character_library_versions from anon, authenticated;
grant select, insert on public.character_library_versions to service_role;

create or replace function public.capture_character_library_version()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  if row(
    old.name, old.description, old.appearance_lock, old.voice_profile,
    old.reference_asset_id, old.consent_metadata, old.provenance
  ) is distinct from row(
    new.name, new.description, new.appearance_lock, new.voice_profile,
    new.reference_asset_id, new.consent_metadata, new.provenance
  ) then
    insert into public.character_library_versions(
      character_id, owner_id, version, snapshot
    ) values (
      old.id, old.owner_id, old.version,
      jsonb_build_object(
        'name', old.name,
        'description', old.description,
        'appearance_lock', old.appearance_lock,
        'voice_profile', old.voice_profile,
        'reference_asset_id', old.reference_asset_id,
        'consent_metadata', old.consent_metadata,
        'provenance', old.provenance,
        'version', old.version
      )
    );
    new.version := old.version + 1;
    new.updated_at := now();
  end if;
  return new;
end;
$$;

drop trigger if exists character_library_version_before_update on public.character_library;
create trigger character_library_version_before_update
before update on public.character_library
for each row execute function public.capture_character_library_version();

comment on table public.character_library_versions is
  'Append-only owner-private snapshots of previous canonical character profiles; written by the version trigger.';
