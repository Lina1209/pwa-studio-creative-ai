-- Assertions for one-time image quote lifecycle. Disposable CI database only.
do $test$
declare
  v_quote_id uuid := gen_random_uuid();
  v_fingerprint text := repeat('a', 64);
  v_job_id uuid;
  v_cost numeric;
  v_replay_rejected boolean := false;
  v_wrong_owner_rejected boolean := false;
  v_consumed timestamptz;
  v_saved_job uuid;
begin
  insert into public.image_generation_quotes (
    quote_id, owner_id, request_fingerprint, model, aspect_ratio,
    image_size, estimated_cost_usd, expires_at
  ) values (
    v_quote_id,
    '10000000-0000-0000-0000-000000000001',
    v_fingerprint,
    'gemini-3.1-flash-image',
    '1:1',
    '1K',
    0.067,
    now() + interval '10 minutes'
  );

  select c.generation_job_id, c.estimated_cost_usd
    into v_job_id, v_cost
  from public.consume_image_generation_quote(
    '10000000-0000-0000-0000-000000000001',
    v_quote_id,
    v_fingerprint,
    'A valid image prompt for migration test',
    '{"aspect_ratio":"1:1","image_size":"1K"}'::jsonb
  ) c;

  if v_job_id is null or v_cost <> 0.067 then
    raise exception 'Image quote did not create the expected job and price';
  end if;

  select consumed_at, generation_job_id
    into v_consumed, v_saved_job
  from public.image_generation_quotes
  where quote_id = v_quote_id;

  if v_consumed is null or v_saved_job <> v_job_id then
    raise exception 'Image quote consumption was not persisted';
  end if;

  if not exists (
    select 1 from public.generation_jobs
    where id = v_job_id
      and owner_id = '10000000-0000-0000-0000-000000000001'
      and kind = 'image'
      and status = 'processing'
      and settings ->> 'quote_id' = v_quote_id::text
  ) then
    raise exception 'Atomic image generation job is missing or malformed';
  end if;

  begin
    perform * from public.consume_image_generation_quote(
      '10000000-0000-0000-0000-000000000001',
      v_quote_id, v_fingerprint,
      'A valid image prompt for migration test',
      '{"aspect_ratio":"1:1","image_size":"1K"}'::jsonb
    );
  exception when unique_violation then
    v_replay_rejected := true;
  end;
  if not v_replay_rejected then
    raise exception 'Consumed image quote replay was not rejected';
  end if;

  begin
    perform * from public.consume_image_generation_quote(
      '20000000-0000-0000-0000-000000000001',
      v_quote_id, v_fingerprint,
      'A valid image prompt for migration test',
      '{"aspect_ratio":"1:1","image_size":"1K"}'::jsonb
    );
  exception when no_data_found then
    v_wrong_owner_rejected := true;
  end;
  if not v_wrong_owner_rejected then
    raise exception 'Image quote was accessible to a different owner';
  end if;
end;
$test$;

do $security$
begin
  if not (select relrowsecurity from pg_class where oid = 'public.image_generation_quotes'::regclass) then
    raise exception 'RLS is not enabled on image_generation_quotes';
  end if;
  if has_table_privilege('authenticated', 'public.image_generation_quotes', 'SELECT')
     or has_table_privilege('authenticated', 'public.image_generation_quotes', 'INSERT')
     or has_table_privilege('anon', 'public.image_generation_quotes', 'SELECT') then
    raise exception 'Client roles unexpectedly have image quote table access';
  end if;
  if has_function_privilege('authenticated',
       'public.consume_image_generation_quote(uuid,uuid,text,text,jsonb)', 'EXECUTE')
     or has_function_privilege('anon',
       'public.consume_image_generation_quote(uuid,uuid,text,text,jsonb)', 'EXECUTE') then
    raise exception 'Client roles unexpectedly can consume image quotes';
  end if;
end;
$security$;
