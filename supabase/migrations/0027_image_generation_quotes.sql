-- Server-owned, one-time image quotes and atomic job/quota consumption.
-- Quotes are inserted only by the backend using the service-role key.
create table if not exists public.image_generation_quotes (
  quote_id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete cascade,
  request_fingerprint text not null check (request_fingerprint ~ '^[0-9a-f]{64}$'),
  model text not null,
  aspect_ratio text not null check (aspect_ratio in ('1:1','3:4','4:3','9:16','16:9')),
  image_size text not null check (image_size in ('1K','2K')),
  estimated_cost_usd numeric(12,6) not null check (estimated_cost_usd >= 0),
  expires_at timestamptz not null,
  consumed_at timestamptz,
  generation_job_id uuid references public.generation_jobs(id) on delete restrict,
  created_at timestamptz not null default now(),
  check ((consumed_at is null and generation_job_id is null)
      or (consumed_at is not null and generation_job_id is not null))
);

create index if not exists image_generation_quotes_owner_expiry_idx
  on public.image_generation_quotes(owner_id, expires_at desc);
alter table public.image_generation_quotes enable row level security;
revoke all on public.image_generation_quotes from public, anon, authenticated;
grant select, insert, update on public.image_generation_quotes to service_role;

create or replace function public.consume_image_generation_quote(
  p_owner_id uuid,
  p_quote_id uuid,
  p_request_fingerprint text,
  p_prompt text,
  p_settings jsonb
)
returns table (generation_job_id uuid, estimated_cost_usd numeric)
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_quote public.image_generation_quotes%rowtype;
  v_recent_count integer;
  v_job_id uuid;
  v_now timestamptz := now();
begin
  if p_owner_id is null or p_quote_id is null
     or p_request_fingerprint is null
     or p_request_fingerprint !~ '^[0-9a-f]{64}
     or p_prompt is null or char_length(btrim(p_prompt)) not between 10 and 3000
     or p_settings is null
     or jsonb_typeof(p_settings) <> 'object' then
    raise exception using errcode = '22023', message = 'invalid_image_quote_request';
  end if;

  select q.* into v_quote
  from public.image_generation_quotes q
  where q.quote_id = p_quote_id and q.owner_id = p_owner_id
  for update;

  if not found then
    raise exception using errcode = 'P0002', message = 'image_quote_not_found';
  end if;
  if v_quote.request_fingerprint <> p_request_fingerprint then
    raise exception using errcode = '22023', message = 'image_quote_fingerprint_mismatch';
  end if;
  if v_quote.consumed_at is not null then
    raise exception using errcode = '23505', message = 'image_quote_already_consumed';
  end if;
  if v_quote.expires_at <= v_now then
    raise exception using errcode = '22023', message = 'image_quote_expired';
  end if;

  -- Match the existing rolling 24-hour reservation policy and serialize
  -- concurrent requests for this owner before checking/inserting the slot.
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended(p_owner_id::text, 0)
  );
  select count(*)::integer into v_recent_count
  from public.image_generation_quota_reservations r
  where r.owner_id = p_owner_id
    and r.reserved_at > v_now - interval '24 hours';
  if v_recent_count >= 5 then
    raise exception using errcode = '54000', message = 'image_generation_daily_limit';
  end if;

  insert into public.image_generation_quota_reservations(owner_id)
  values (p_owner_id);

  v_job_id := pg_catalog.gen_random_uuid();
  insert into public.generation_jobs (
    id, owner_id, kind, provider, model, status, prompt, settings,
    estimated_cost_usd, currency, confirmation_required, confirmed_at
  ) values (
    v_job_id, p_owner_id, 'image', 'gemini', v_quote.model, 'processing',
    btrim(p_prompt), p_settings || jsonb_build_object('quote_id', p_quote_id::text),
    v_quote.estimated_cost_usd, 'USD', true, v_now
  );

  update public.image_generation_quotes
  set consumed_at = v_now, generation_job_id = v_job_id
  where quote_id = p_quote_id and owner_id = p_owner_id;

  return query select v_job_id, v_quote.estimated_cost_usd;
end;
$$;

revoke all on function public.consume_image_generation_quote(uuid, uuid, text, text, jsonb)
  from public, anon, authenticated;
grant execute on function public.consume_image_generation_quote(uuid, uuid, text, text, jsonb)
  to service_role;

     or p_prompt is null or char_length(btrim(p_prompt)) not between 10 and 3000
     or p_settings is null
     or jsonb_typeof(p_settings) <> 'object' then
    raise exception using errcode = '22023', message = 'invalid_image_quote_request';
  end if;

  select q.* into v_quote
  from public.image_generation_quotes q
  where q.quote_id = p_quote_id and q.owner_id = p_owner_id
  for update;

  if not found then
    raise exception using errcode = 'P0002', message = 'image_quote_not_found';
  end if;
  if v_quote.request_fingerprint <> p_request_fingerprint then
    raise exception using errcode = '22023', message = 'image_quote_fingerprint_mismatch';
  end if;
  if v_quote.consumed_at is not null then
    raise exception using errcode = '23505', message = 'image_quote_already_consumed';
  end if;
  if v_quote.expires_at <= v_now then
    raise exception using errcode = '22023', message = 'image_quote_expired';
  end if;

  -- Match the existing rolling 24-hour reservation policy and serialize
  -- concurrent requests for this owner before checking/inserting the slot.
  perform pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended(p_owner_id::text, 0)
  );
  select count(*)::integer into v_recent_count
  from public.image_generation_quota_reservations r
  where r.owner_id = p_owner_id
    and r.reserved_at > v_now - interval '24 hours';
  if v_recent_count >= 5 then
    raise exception using errcode = '54000', message = 'image_generation_daily_limit';
  end if;

  insert into public.image_generation_quota_reservations(owner_id)
  values (p_owner_id);

  v_job_id := pg_catalog.gen_random_uuid();
  insert into public.generation_jobs (
    id, owner_id, kind, provider, model, status, prompt, settings,
    estimated_cost_usd, currency, confirmation_required, confirmed_at
  ) values (
    v_job_id, p_owner_id, 'image', 'gemini', v_quote.model, 'processing',
    btrim(p_prompt), p_settings || jsonb_build_object('quote_id', p_quote_id::text),
    v_quote.estimated_cost_usd, 'USD', true, v_now
  );

  update public.image_generation_quotes
  set consumed_at = v_now, generation_job_id = v_job_id
  where quote_id = p_quote_id and owner_id = p_owner_id;

  return query select v_job_id, v_quote.estimated_cost_usd;
end;
$$;

revoke all on function public.consume_image_generation_quote(uuid, uuid, text, text, jsonb)
  from public, anon, authenticated;
grant execute on function public.consume_image_generation_quote(uuid, uuid, text, text, jsonb)
  to service_role;
