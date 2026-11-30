-- PROPOSAL ONLY — apply after 0012–0015 on disposable PostgreSQL 17.
-- Never move into supabase/migrations or apply to the live project without review.
-- Atomically binds a generated private media row to the current generation lease.
begin;

do $$
declare
  v_media regclass := to_regclass('public.media_assets');
  v_jobs regclass := to_regclass('public.generation_jobs');
  v_missing text;
begin
  if v_jobs is null then
    raise exception 'Prerequisite missing: public.generation_jobs (apply 0012–0015 first)';
  end if;
  if v_media is null then
    raise exception 'Prerequisite missing: public.media_assets';
  end if;

  select string_agg(required.column_name, ', ' order by required.column_name)
    into v_missing
  from (values
    ('id','uuid','NO'),
    ('owner_id','uuid','NO'),
    ('project_id','uuid','YES'),
    ('file_name','text','NO'),
    ('file_type','text','YES'),
    ('storage_path','text','YES'),
    ('metadata','jsonb','NO')
  ) as required(column_name,data_type,is_nullable)
  left join information_schema.columns actual
    on actual.table_schema='public'
   and actual.table_name='media_assets'
   and actual.column_name=required.column_name
   and actual.data_type=required.data_type
   and actual.is_nullable=required.is_nullable
  where actual.column_name is null;

  if v_missing is not null then
    raise exception 'public.media_assets does not match the verified legacy schema; incompatible/missing columns: %',v_missing;
  end if;

  if exists (
    select 1 from pg_constraint
    where conrelid=v_jobs and conname='generation_jobs_result_asset_id_fkey'
  ) or exists (
    select 1 from pg_attribute
    where attrelid=v_jobs and attname='result_asset_id' and not attisdropped
  ) then
    raise exception 'generation_jobs result_asset_id already exists; inspect and reconcile before applying proposal';
  end if;
end;
$$;

-- Canonical job-to-asset association is held in a private table, never inferred
-- from user-writable media_assets.metadata. This prevents an authenticated
-- owner from spoofing a generation receipt by inserting their own media row.
create table public.generation_media_asset_commits (
  job_id uuid primary key references public.generation_jobs(id) on delete cascade,
  asset_id uuid not null unique references public.media_assets(id) on delete restrict,
  owner_id uuid not null,
  project_id uuid,
  job_attempt integer not null check (job_attempt between 1 and 8),
  object_path text not null unique,
  file_name text not null,
  file_type text not null,
  size_bytes bigint not null check (size_bytes between 1 and 52428800),
  sha256 text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  category text not null check (category in ('image','audio','video')),
  schema_version integer not null default 1 check (schema_version=1),
  created_at timestamptz not null default now()
);

alter table public.generation_media_asset_commits enable row level security;
revoke all on public.generation_media_asset_commits from public,anon,authenticated;
grant all on public.generation_media_asset_commits to service_role;

alter table public.generation_jobs
  add column result_asset_id uuid,
  add constraint generation_jobs_result_asset_id_fkey
    foreign key (result_asset_id)
    references public.media_assets(id)
    on delete set null;

create unique index generation_jobs_result_asset_id_unique
  on public.generation_jobs(result_asset_id)
  where result_asset_id is not null;

-- The cleanup queue is deliberately private and separate from the existing
-- generation admission outbox event type. It records exact object keys only.
create table public.generation_media_cleanup_jobs (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null,
  object_path text not null unique,
  reason_code text not null
    check (reason_code in (
      'worker_lease_lost','media_record_failed','duplicate_job_output',
      'asset_binding_mismatch'
    )),
  status text not null default 'pending'
    check (status in ('pending','processing','retry','completed','dead_letter')),
  attempt_count integer not null default 0 check (attempt_count between 0 and 8),
  next_attempt_at timestamptz not null default now(),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz,
  last_error_code text
    check (last_error_code is null or last_error_code ~ '^[a-zA-Z0-9_.-]{1,100}$'),
  constraint generation_media_cleanup_status_timestamp check (
    (status='completed' and completed_at is not null)
    or (status<>'completed' and completed_at is null)
  )
);

create index generation_media_cleanup_claim_idx
  on public.generation_media_cleanup_jobs(next_attempt_at,created_at,id)
  where status in ('pending','retry');

alter table public.generation_media_cleanup_jobs enable row level security;
revoke all on public.generation_media_cleanup_jobs from public,anon,authenticated;
grant all on public.generation_media_cleanup_jobs to service_role;

-- A cleanup row is a permanent tombstone for its exact object path. The
-- transaction-scoped advisory lock serializes enqueue against every legacy
-- media_assets INSERT or storage_path/owner_id UPDATE, including browser
-- writes that bypass the generation RPC. Once queued, a path can never be
-- adopted/reused while or after the external Storage delete is in flight.
create function public.guard_generated_media_cleanup_path()
returns trigger
language plpgsql
security definer
set search_path=pg_catalog,public
as $guard$
begin
  if new.storage_path is null then
    return new;
  end if;

  if position('/generated/' in new.storage_path)>0 then
    if new.owner_id is null
       or new.storage_path !~ (
         '^'||new.owner_id::text||'/generated/[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}[.](jpg|png|webp|gif|mp3|m4a|wav|ogg|webm|mp4|mov)'||pg_catalog.chr(36)
       ) then
      raise exception 'Generated media path does not match its owner'
        using errcode='23514';
    end if;

    perform pg_catalog.pg_advisory_xact_lock(
      pg_catalog.hashtextextended(new.storage_path, 731942817)
    );

    if exists (
      select 1 from public.generation_media_cleanup_jobs q
      where q.object_path=new.storage_path
    ) then
      raise exception 'Generated media path is permanently reserved for cleanup'
        using errcode='55000';
    end if;
  end if;

  return new;
end;
$guard$;

revoke all on function public.guard_generated_media_cleanup_path()
  from public,anon,authenticated;

create trigger media_assets_guard_generated_cleanup_path_insert
before insert on public.media_assets
for each row execute function public.guard_generated_media_cleanup_path();

create trigger media_assets_guard_generated_cleanup_path_update
before update of owner_id,storage_path on public.media_assets
for each row execute function public.guard_generated_media_cleanup_path();
create function public.commit_generation_media_asset(
  p_job_id uuid,
  p_attempt integer,
  p_lease_token uuid,
  p_object_path text,
  p_file_name text,
  p_file_type text,
  p_size_bytes bigint,
  p_sha256 text
)
returns table(
  asset_id uuid,
  owner_id uuid,
  project_id uuid,
  file_name text,
  file_type text,
  created_at timestamptz,
  metadata jsonb,
  created boolean
)
language plpgsql
security definer
set search_path=pg_catalog,public
as $$
declare
  v_job public.generation_jobs%rowtype;
  v_ext text;
  v_category text;
  v_expected_name text;
  v_asset public.media_assets%rowtype;
  v_existing public.media_assets%rowtype;
  v_commit public.generation_media_asset_commits%rowtype;
  v_created boolean := false;
begin
  if p_job_id is null or p_attempt is null or p_attempt not between 1 and 8
     or p_lease_token is null or p_object_path is null or p_file_name is null or p_file_type is null
     or p_size_bytes is null or p_size_bytes not between 1 and 52428800
     or p_sha256 is null or p_sha256 !~ '^[0-9a-f]{64}$' then
    raise exception 'Invalid generated media commit parameters' using errcode='22023';
  end if;

  select j.* into v_job
  from public.generation_jobs j
  where j.id=p_job_id
    and j.status='running'
    and j.attempt_count=p_attempt
    and j.lease_token=p_lease_token
    and j.lease_expires_at>pg_catalog.clock_timestamp()
  for update;

  if not found then
    raise exception 'Generation worker lease is stale or job is not running' using errcode='55000';
  end if;

  case p_file_type
    when 'image/jpeg' then v_ext:='jpg'; v_category:='image';
    when 'image/png' then v_ext:='png'; v_category:='image';
    when 'image/webp' then v_ext:='webp'; v_category:='image';
    when 'image/gif' then v_ext:='gif'; v_category:='image';
    when 'audio/mpeg' then v_ext:='mp3'; v_category:='audio';
    when 'audio/mp4' then v_ext:='m4a'; v_category:='audio';
    when 'audio/wav' then v_ext:='wav'; v_category:='audio';
    when 'audio/ogg' then v_ext:='ogg'; v_category:='audio';
    when 'audio/webm' then v_ext:='webm'; v_category:='audio';
    when 'video/mp4' then v_ext:='mp4'; v_category:='video';
    when 'video/webm' then v_ext:='webm'; v_category:='video';
    when 'video/quicktime' then v_ext:='mov'; v_category:='video';
    else raise exception 'Generated media type is not allowed' using errcode='22023';
  end case;

  v_expected_name:='generated-'||left(v_job.id::text,8)||'.'||v_ext;
  if p_file_name is distinct from v_expected_name
     or p_object_path !~ (
       '^'||v_job.user_id::text||'/generated/[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\.'||v_ext||'$'
     ) then
    raise exception 'Generated media object identity is invalid' using errcode='22023';
  end if;

  -- A previous canonical row is returned idempotently. Normally a successful
  -- commit also terminally completes the job in this same transaction.
  select c.* into v_commit
  from public.generation_media_asset_commits c
  where c.job_id=v_job.id
  for update;

  if found then
    select m.* into v_asset
    from public.media_assets m
    where m.id=v_commit.asset_id
      and m.owner_id=v_commit.owner_id
    for update;
    if not found then
      raise exception 'Canonical generated media mapping points to a missing or mismatched asset'
        using errcode='55000';
    end if;
    -- Only the private server-written association is canonical. Metadata on
    -- media_assets is descriptive and may be user-writable under legacy RLS.
    if v_commit.owner_id is distinct from v_job.user_id
       or v_commit.project_id is distinct from v_job.project_id
       or v_commit.job_attempt is distinct from v_job.attempt_count
       or v_commit.object_path is distinct from p_object_path
       or v_commit.file_name is distinct from v_expected_name
       or v_commit.file_type is distinct from p_file_type
       or v_commit.size_bytes is distinct from p_size_bytes
       or v_commit.sha256 is distinct from p_sha256
       or v_commit.category is distinct from v_category
       or v_commit.schema_version is distinct from 1
       or v_asset.project_id is distinct from v_job.project_id
       or v_asset.file_name is distinct from v_expected_name
       or v_asset.file_type is distinct from p_file_type
       or v_asset.storage_path is distinct from p_object_path
       or v_asset.metadata->>'source' is distinct from 'generation'
       or v_asset.metadata->>'generation_job_id' is distinct from v_job.id::text
       or v_asset.metadata->>'job_attempt' is distinct from v_job.attempt_count::text
       or v_asset.metadata->>'sha256' is distinct from p_sha256
       or v_asset.metadata->>'size_bytes' is distinct from p_size_bytes::text
       or v_asset.metadata->>'category' is distinct from v_category
       or v_asset.metadata->>'moderation_status' is distinct from 'pending'
       or v_asset.metadata->>'schema_version' is distinct from '1' then
      raise exception 'Existing generated media receipt does not match this job attempt'
        using errcode='55000';
    end if;

    update public.generation_jobs
       set status='succeeded',completed_at=pg_catalog.clock_timestamp(),
           result_asset_id=v_asset.id,
           worker_id=null,lease_token=null,lease_expires_at=null,
           heartbeat_at=null,next_attempt_at=null,last_error_code=null,
           updated_at=pg_catalog.clock_timestamp()
     where id=v_job.id;

    return query select v_asset.id,v_asset.owner_id,v_asset.project_id,
      v_asset.file_name,v_asset.file_type,v_asset.created_at,v_asset.metadata,false;
    return;
  end if;

  -- A pre-existing object-path row without the private canonical mapping is
  -- a conflict, not a successful receipt. Never create a second media row
  -- pointing at the same Storage object or adopt user-writable metadata.
  select m.* into v_existing
  from public.media_assets m
  where m.storage_path=p_object_path
  for update;
  if found then
    raise exception 'Generated media object path is already occupied by a non-canonical asset'
      using errcode='55000';
  end if;

  insert into public.media_assets(
    owner_id,project_id,file_name,file_type,storage_path,metadata
  ) values (
    v_job.user_id,v_job.project_id,v_expected_name,p_file_type,p_object_path,
    jsonb_build_object(
      'source','generation',
      'generation_job_id',v_job.id::text,
      'job_attempt',v_job.attempt_count,
      'sha256',p_sha256,
      'size_bytes',p_size_bytes,
      'category',v_category,
      'moderation_status','pending',
      'schema_version',1
    )
  )
  returning * into v_asset;
  v_created:=true;

  insert into public.generation_media_asset_commits(
    job_id,asset_id,owner_id,project_id,job_attempt,object_path,
    file_name,file_type,size_bytes,sha256,category,schema_version
  ) values (
    v_job.id,v_asset.id,v_job.user_id,v_job.project_id,v_job.attempt_count,
    p_object_path,v_expected_name,p_file_type,p_size_bytes,p_sha256,
    v_category,1
  );

  -- Asset insertion, private canonical mapping and job success are atomic. A lost response can be safely
  -- reconciled by reading the owner-scoped job receipt; no second asset can win.
  update public.generation_jobs
     set status='succeeded',completed_at=pg_catalog.clock_timestamp(),
         result_asset_id=v_asset.id,
         worker_id=null,lease_token=null,lease_expires_at=null,
         heartbeat_at=null,next_attempt_at=null,last_error_code=null,
         updated_at=pg_catalog.clock_timestamp()
   where id=v_job.id;

  return query select v_asset.id,v_asset.owner_id,v_asset.project_id,
    v_asset.file_name,v_asset.file_type,v_asset.created_at,v_asset.metadata,v_created;
end;
$$;

create function public.enqueue_generation_media_cleanup(
  p_owner_id uuid,
  p_object_path text,
  p_reason_code text
)
returns uuid
language plpgsql
security definer
set search_path=pg_catalog,public
as $$
declare
  v_id uuid;
begin
  if p_owner_id is null or p_object_path is null or p_reason_code is null
     or p_reason_code not in (
       'worker_lease_lost','media_record_failed','duplicate_job_output',
       'asset_binding_mismatch'
     )
     or p_object_path !~ (
       '^'||p_owner_id::text||'/generated/[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\.(jpg|png|webp|gif|mp3|m4a|wav|ogg|webm|mp4|mov)$'
     ) then
    raise exception 'Invalid generated media cleanup identity' using errcode='22023';
  end if;

  -- Serialize this check/insert with the trigger on media_assets. The
  -- durable queue row becomes a permanent path tombstone, so no direct
  -- legacy client write can create a new reference after the worker's check.
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended(p_object_path, 731942817)
  );

  if exists (
    select 1 from public.media_assets m
    where m.owner_id=p_owner_id and m.storage_path=p_object_path
  ) then
    raise exception 'Generated media object is already referenced by an asset'
      using errcode='55000';
  end if;

  insert into public.generation_media_cleanup_jobs(owner_id,object_path,reason_code)
  values(p_owner_id,p_object_path,p_reason_code)
  on conflict(object_path) do update
    set updated_at=pg_catalog.clock_timestamp()
  returning id into v_id;

  return v_id;
end;
$$;

revoke all on function public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text)
  from public,anon,authenticated;
revoke all on function public.enqueue_generation_media_cleanup(uuid,text,text)
  from public,anon,authenticated;
grant execute on function public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text)
  to service_role;
grant execute on function public.enqueue_generation_media_cleanup(uuid,text,text)
  to service_role;

comment on function public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text) is
  'Atomically verifies the current worker lease, inserts one private legacy media_assets row, and marks the generation job succeeded.';
comment on table public.generation_media_cleanup_jobs is
  'Private exact-object cleanup queue for failed generated media ingestion compensation.';
comment on function public.enqueue_generation_media_cleanup(uuid,text,text) is
  'Service-role-only idempotent enqueue of one validated owner-prefixed generated Storage object for cleanup.';

commit;

       ) then
      raise exception 'Generated media path does not match its owner'
        using errcode='23514';
    end if;

    perform pg_catalog.pg_advisory_xact_lock(
      pg_catalog.hashtextextended(new.storage_path, 731942817)
    );

    if exists (
      select 1 from public.generation_media_cleanup_jobs q
      where q.object_path=new.storage_path
    ) then
      raise exception 'Generated media path is permanently reserved for cleanup'
        using errcode='55000';
    end if;
  end if;

  return new;
end;
$;

revoke all on function public.guard_generated_media_cleanup_path()
  from public,anon,authenticated;

create trigger media_assets_guard_generated_cleanup_path
before insert or update of owner_id,storage_path on public.media_assets
for each row execute function public.guard_generated_media_cleanup_path();

create function public.commit_generation_media_asset(
  p_job_id uuid,
  p_attempt integer,
  p_lease_token uuid,
  p_object_path text,
  p_file_name text,
  p_file_type text,
  p_size_bytes bigint,
  p_sha256 text
)
returns table(
  asset_id uuid,
  owner_id uuid,
  project_id uuid,
  file_name text,
  file_type text,
  created_at timestamptz,
  metadata jsonb,
  created boolean
)
language plpgsql
security definer
set search_path=pg_catalog,public
as $$
declare
  v_job public.generation_jobs%rowtype;
  v_ext text;
  v_category text;
  v_expected_name text;
  v_asset public.media_assets%rowtype;
  v_existing public.media_assets%rowtype;
  v_commit public.generation_media_asset_commits%rowtype;
  v_created boolean := false;
begin
  if p_job_id is null or p_attempt is null or p_attempt not between 1 and 8
     or p_lease_token is null or p_object_path is null or p_file_name is null or p_file_type is null
     or p_size_bytes is null or p_size_bytes not between 1 and 52428800
     or p_sha256 is null or p_sha256 !~ '^[0-9a-f]{64}$' then
    raise exception 'Invalid generated media commit parameters' using errcode='22023';
  end if;

  select j.* into v_job
  from public.generation_jobs j
  where j.id=p_job_id
    and j.status='running'
    and j.attempt_count=p_attempt
    and j.lease_token=p_lease_token
    and j.lease_expires_at>pg_catalog.clock_timestamp()
  for update;

  if not found then
    raise exception 'Generation worker lease is stale or job is not running' using errcode='55000';
  end if;

  case p_file_type
    when 'image/jpeg' then v_ext:='jpg'; v_category:='image';
    when 'image/png' then v_ext:='png'; v_category:='image';
    when 'image/webp' then v_ext:='webp'; v_category:='image';
    when 'image/gif' then v_ext:='gif'; v_category:='image';
    when 'audio/mpeg' then v_ext:='mp3'; v_category:='audio';
    when 'audio/mp4' then v_ext:='m4a'; v_category:='audio';
    when 'audio/wav' then v_ext:='wav'; v_category:='audio';
    when 'audio/ogg' then v_ext:='ogg'; v_category:='audio';
    when 'audio/webm' then v_ext:='webm'; v_category:='audio';
    when 'video/mp4' then v_ext:='mp4'; v_category:='video';
    when 'video/webm' then v_ext:='webm'; v_category:='video';
    when 'video/quicktime' then v_ext:='mov'; v_category:='video';
    else raise exception 'Generated media type is not allowed' using errcode='22023';
  end case;

  v_expected_name:='generated-'||left(v_job.id::text,8)||'.'||v_ext;
  if p_file_name is distinct from v_expected_name
     or p_object_path !~ (
       '^'||v_job.user_id::text||'/generated/[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\.'||v_ext||'$'
     ) then
    raise exception 'Generated media object identity is invalid' using errcode='22023';
  end if;

  -- A previous canonical row is returned idempotently. Normally a successful
  -- commit also terminally completes the job in this same transaction.
  select c.* into v_commit
  from public.generation_media_asset_commits c
  where c.job_id=v_job.id
  for update;

  if found then
    select m.* into v_asset
    from public.media_assets m
    where m.id=v_commit.asset_id
      and m.owner_id=v_commit.owner_id
    for update;
    if not found then
      raise exception 'Canonical generated media mapping points to a missing or mismatched asset'
        using errcode='55000';
    end if;
    -- Only the private server-written association is canonical. Metadata on
    -- media_assets is descriptive and may be user-writable under legacy RLS.
    if v_commit.owner_id is distinct from v_job.user_id
       or v_commit.project_id is distinct from v_job.project_id
       or v_commit.job_attempt is distinct from v_job.attempt_count
       or v_commit.object_path is distinct from p_object_path
       or v_commit.file_name is distinct from v_expected_name
       or v_commit.file_type is distinct from p_file_type
       or v_commit.size_bytes is distinct from p_size_bytes
       or v_commit.sha256 is distinct from p_sha256
       or v_commit.category is distinct from v_category
       or v_commit.schema_version is distinct from 1
       or v_asset.project_id is distinct from v_job.project_id
       or v_asset.file_name is distinct from v_expected_name
       or v_asset.file_type is distinct from p_file_type
       or v_asset.storage_path is distinct from p_object_path
       or v_asset.metadata->>'source' is distinct from 'generation'
       or v_asset.metadata->>'generation_job_id' is distinct from v_job.id::text
       or v_asset.metadata->>'job_attempt' is distinct from v_job.attempt_count::text
       or v_asset.metadata->>'sha256' is distinct from p_sha256
       or v_asset.metadata->>'size_bytes' is distinct from p_size_bytes::text
       or v_asset.metadata->>'category' is distinct from v_category
       or v_asset.metadata->>'moderation_status' is distinct from 'pending'
       or v_asset.metadata->>'schema_version' is distinct from '1' then
      raise exception 'Existing generated media receipt does not match this job attempt'
        using errcode='55000';
    end if;

    update public.generation_jobs
       set status='succeeded',completed_at=pg_catalog.clock_timestamp(),
           result_asset_id=v_asset.id,
           worker_id=null,lease_token=null,lease_expires_at=null,
           heartbeat_at=null,next_attempt_at=null,last_error_code=null,
           updated_at=pg_catalog.clock_timestamp()
     where id=v_job.id;

    return query select v_asset.id,v_asset.owner_id,v_asset.project_id,
      v_asset.file_name,v_asset.file_type,v_asset.created_at,v_asset.metadata,false;
    return;
  end if;

  -- A pre-existing object-path row without the private canonical mapping is
  -- a conflict, not a successful receipt. Never create a second media row
  -- pointing at the same Storage object or adopt user-writable metadata.
  select m.* into v_existing
  from public.media_assets m
  where m.storage_path=p_object_path
  for update;
  if found then
    raise exception 'Generated media object path is already occupied by a non-canonical asset'
      using errcode='55000';
  end if;

  insert into public.media_assets(
    owner_id,project_id,file_name,file_type,storage_path,metadata
  ) values (
    v_job.user_id,v_job.project_id,v_expected_name,p_file_type,p_object_path,
    jsonb_build_object(
      'source','generation',
      'generation_job_id',v_job.id::text,
      'job_attempt',v_job.attempt_count,
      'sha256',p_sha256,
      'size_bytes',p_size_bytes,
      'category',v_category,
      'moderation_status','pending',
      'schema_version',1
    )
  )
  returning * into v_asset;
  v_created:=true;

  insert into public.generation_media_asset_commits(
    job_id,asset_id,owner_id,project_id,job_attempt,object_path,
    file_name,file_type,size_bytes,sha256,category,schema_version
  ) values (
    v_job.id,v_asset.id,v_job.user_id,v_job.project_id,v_job.attempt_count,
    p_object_path,v_expected_name,p_file_type,p_size_bytes,p_sha256,
    v_category,1
  );

  -- Asset insertion, private canonical mapping and job success are atomic. A lost response can be safely
  -- reconciled by reading the owner-scoped job receipt; no second asset can win.
  update public.generation_jobs
     set status='succeeded',completed_at=pg_catalog.clock_timestamp(),
         result_asset_id=v_asset.id,
         worker_id=null,lease_token=null,lease_expires_at=null,
         heartbeat_at=null,next_attempt_at=null,last_error_code=null,
         updated_at=pg_catalog.clock_timestamp()
   where id=v_job.id;

  return query select v_asset.id,v_asset.owner_id,v_asset.project_id,
    v_asset.file_name,v_asset.file_type,v_asset.created_at,v_asset.metadata,v_created;
end;
$$;

create function public.enqueue_generation_media_cleanup(
  p_owner_id uuid,
  p_object_path text,
  p_reason_code text
)
returns uuid
language plpgsql
security definer
set search_path=pg_catalog,public
as $$
declare
  v_id uuid;
begin
  if p_owner_id is null or p_object_path is null or p_reason_code is null
     or p_reason_code not in (
       'worker_lease_lost','media_record_failed','duplicate_job_output',
       'asset_binding_mismatch'
     )
     or p_object_path !~ (
       '^'||p_owner_id::text||'/generated/[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\.(jpg|png|webp|gif|mp3|m4a|wav|ogg|webm|mp4|mov)$'
     ) then
    raise exception 'Invalid generated media cleanup identity' using errcode='22023';
  end if;

  -- Never enqueue an object that is already referenced by a canonical
  -- media row. The worker performs the same check again immediately before
  -- Storage deletion as defense in depth.
  if exists (
    select 1 from public.media_assets m
    where m.owner_id=p_owner_id and m.storage_path=p_object_path
  ) then
    raise exception 'Generated media object is already referenced by an asset'
      using errcode='55000';
  end if;

  insert into public.generation_media_cleanup_jobs(owner_id,object_path,reason_code)
  values(p_owner_id,p_object_path,p_reason_code)
  on conflict(object_path) do update
    set updated_at=pg_catalog.clock_timestamp()
  returning id into v_id;

  return v_id;
end;
$$;

revoke all on function public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text)
  from public,anon,authenticated;
revoke all on function public.enqueue_generation_media_cleanup(uuid,text,text)
  from public,anon,authenticated;
grant execute on function public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text)
  to service_role;
grant execute on function public.enqueue_generation_media_cleanup(uuid,text,text)
  to service_role;

comment on function public.commit_generation_media_asset(uuid,integer,uuid,text,text,text,bigint,text) is
  'Atomically verifies the current worker lease, inserts one private legacy media_assets row, and marks the generation job succeeded.';
comment on table public.generation_media_cleanup_jobs is
  'Private exact-object cleanup queue for failed generated media ingestion compensation.';
comment on function public.enqueue_generation_media_cleanup(uuid,text,text) is
  'Service-role-only idempotent enqueue of one validated owner-prefixed generated Storage object for cleanup.';

commit;
