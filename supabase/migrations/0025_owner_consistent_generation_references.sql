-- Enforce owner-consistent references between projects, generation jobs and media assets.
-- PostgreSQL 15+ supports SET NULL on selected FK columns. This preserves owner_id
-- while detaching a deleted project/job. Apply only after reviewing the preflight.

do $$
begin
  if exists (
    select 1 from public.generation_jobs j
    join public.projects p on p.id = j.project_id
    where j.project_id is not null and j.owner_id <> p.owner_id
  ) then
    raise exception 'Cannot add owner-scoped generation project FK: cross-owner generation_jobs rows exist';
  end if;

  if exists (
    select 1 from public.media_assets a
    join public.projects p on p.id = a.project_id
    where a.project_id is not null and a.owner_id <> p.owner_id
  ) then
    raise exception 'Cannot add owner-scoped media project FK: cross-owner media_assets project rows exist';
  end if;

  if exists (
    select 1 from public.media_assets a
    join public.generation_jobs j on j.id = a.generation_job_id
    where a.generation_job_id is not null and a.owner_id <> j.owner_id
  ) then
    raise exception 'Cannot add owner-scoped media job FK: cross-owner media_assets job rows exist';
  end if;
end;
$$;

create unique index if not exists projects_id_owner_id_uidx
  on public.projects(id, owner_id);

create unique index if not exists generation_jobs_id_owner_id_uidx
  on public.generation_jobs(id, owner_id);

create index if not exists generation_jobs_project_owner_idx
  on public.generation_jobs(project_id, owner_id)
  where project_id is not null;

create index if not exists media_assets_project_owner_idx
  on public.media_assets(project_id, owner_id)
  where project_id is not null;

create index if not exists media_assets_job_owner_idx
  on public.media_assets(generation_job_id, owner_id)
  where generation_job_id is not null;

do $$
begin
  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.generation_jobs'::regclass
      and conname = 'generation_jobs_project_owner_fkey'
  ) then
    alter table public.generation_jobs
      add constraint generation_jobs_project_owner_fkey
      foreign key (project_id, owner_id)
      references public.projects(id, owner_id)
      on delete set null (project_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_project_owner_fkey'
  ) then
    alter table public.media_assets
      add constraint media_assets_project_owner_fkey
      foreign key (project_id, owner_id)
      references public.projects(id, owner_id)
      on delete set null (project_id);
  end if;

  if not exists (
    select 1 from pg_constraint
    where conrelid = 'public.media_assets'::regclass
      and conname = 'media_assets_generation_job_owner_fkey'
  ) then
    alter table public.media_assets
      add constraint media_assets_generation_job_owner_fkey
      foreign key (generation_job_id, owner_id)
      references public.generation_jobs(id, owner_id)
      on delete set null (generation_job_id);
  end if;
end;
$$;
