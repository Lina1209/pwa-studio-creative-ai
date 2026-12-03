\set ON_ERROR_STOP on
-- Synthetic copies of live trigger/quota contracts; PostgreSQL 17 disposable CI only.
CREATE OR REPLACE FUNCTION public.touch_assistant_conversation_updated_at() RETURNS trigger
LANGUAGE plpgsql SET search_path TO '' AS $$
BEGIN
 UPDATE public.assistant_conversations SET updated_at=now() WHERE id=NEW.conversation_id;
 RETURN NEW;
END;$$;
CREATE TRIGGER assistant_message_updates_conversation AFTER INSERT ON public.assistant_messages
FOR EACH ROW EXECUTE FUNCTION public.touch_assistant_conversation_updated_at();

CREATE OR REPLACE FUNCTION public.enforce_unique_user_profile_display_name() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'public' AS $$
DECLARE normalized_name text;
BEGIN
 normalized_name := lower(btrim(NEW.display_name));
 PERFORM pg_advisory_xact_lock(hashtextextended(normalized_name,0));
 IF EXISTS (SELECT 1 FROM public.user_profiles p WHERE lower(btrim(p.display_name))=normalized_name AND p.user_id<>NEW.user_id) THEN
  RAISE EXCEPTION USING errcode='23505',message='This display name is already in use.';
 END IF;
 RETURN NEW;
END;$$;
CREATE TRIGGER user_profiles_unique_display_name BEFORE INSERT OR UPDATE ON public.user_profiles
FOR EACH ROW EXECUTE FUNCTION public.enforce_unique_user_profile_display_name();

CREATE OR REPLACE FUNCTION public.consume_kati_realtime_session(p_user_id uuid,p_hourly_limit integer DEFAULT 3,p_daily_limit integer DEFAULT 10)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path TO 'public' AS $$
DECLARE
 v_hour_bucket timestamptz := date_trunc('hour',timezone('UTC',now())) at time zone 'UTC';
 v_day_bucket date := (timezone('UTC',now()))::date;
 v_hourly_sessions integer; v_daily_sessions integer; v_stored_hour timestamptz; v_stored_day date;
BEGIN
 IF p_user_id IS NULL OR p_hourly_limit<1 OR p_daily_limit<1 THEN RAISE EXCEPTION 'Invalid Kati voice quota arguments'; END IF;
 INSERT INTO public.kati_realtime_voice_usage(user_id,hour_bucket,hourly_sessions,day_bucket,daily_sessions)
 VALUES(p_user_id,v_hour_bucket,0,v_day_bucket,0) ON CONFLICT(user_id) DO NOTHING;
 SELECT hour_bucket,hourly_sessions,day_bucket,daily_sessions INTO v_stored_hour,v_hourly_sessions,v_stored_day,v_daily_sessions
 FROM public.kati_realtime_voice_usage WHERE user_id=p_user_id FOR UPDATE;
 IF v_stored_hour<>v_hour_bucket THEN v_hourly_sessions:=0; END IF;
 IF v_stored_day<>v_day_bucket THEN v_daily_sessions:=0; END IF;
 IF v_hourly_sessions>=p_hourly_limit OR v_daily_sessions>=p_daily_limit THEN RETURN false; END IF;
 UPDATE public.kati_realtime_voice_usage SET hour_bucket=v_hour_bucket,hourly_sessions=v_hourly_sessions+1,
 day_bucket=v_day_bucket,daily_sessions=v_daily_sessions+1,updated_at=now() WHERE user_id=p_user_id;
 RETURN true;
END;$$;
REVOKE ALL ON FUNCTION public.consume_kati_realtime_session(uuid,integer,integer) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.consume_kati_realtime_session(uuid,integer,integer) TO service_role;
