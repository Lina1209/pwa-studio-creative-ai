do $body$
begin
  if to_regclass('public.google_speech_rate_limits') is null then
    raise exception 'google_speech_rate_limit_table_missing';
  end if;
  if to_regprocedure('public.consume_google_speech_rate_limit(uuid)') is null then
    raise exception 'google_speech_rate_limit_function_missing';
  end if;
  if has_table_privilege('anon','public.google_speech_rate_limits','SELECT')
     or has_table_privilege('authenticated','public.google_speech_rate_limits','SELECT')
     or has_table_privilege('service_role','public.google_speech_rate_limits','SELECT') then
    raise exception 'google_speech_rate_limit_table_must_not_be_directly_readable';
  end if;
  if has_function_privilege('anon','public.consume_google_speech_rate_limit(uuid)','EXECUTE')
     or has_function_privilege('authenticated','public.consume_google_speech_rate_limit(uuid)','EXECUTE')
     or not has_function_privilege('service_role','public.consume_google_speech_rate_limit(uuid)','EXECUTE') then
    raise exception 'google_speech_rate_limit_function_grants_invalid';
  end if;
end
$body$;
