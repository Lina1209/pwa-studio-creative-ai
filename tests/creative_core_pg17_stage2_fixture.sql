-- Stage-2 synthetic fixture for the remaining 12 live public tables.
-- PostgreSQL 17 disposable CI database ONLY. Never run against Supabase/production.
\set ON_ERROR_STOP on

CREATE TABLE public.ai_usage (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 request_id uuid NOT NULL UNIQUE,
 user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 endpoint text NOT NULL CHECK (endpoint IN ('chat','prompts')),
 provider text NOT NULL,
 model text NOT NULL,
 input_tokens integer CHECK (input_tokens IS NULL OR input_tokens >= 0),
 output_tokens integer CHECK (output_tokens IS NULL OR output_tokens >= 0),
 total_tokens integer CHECK (total_tokens IS NULL OR total_tokens >= 0),
 cost_usd numeric CHECK (cost_usd IS NULL OR cost_usd >= 0),
 cost_source text,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.assistant_conversations (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 title text NOT NULL DEFAULT 'Новый диалог',
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.assistant_messages (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 conversation_id uuid NOT NULL REFERENCES public.assistant_conversations(id) ON DELETE CASCADE,
 user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 role text NOT NULL CHECK (role IN ('user','assistant')),
 content text NOT NULL CHECK (char_length(content) BETWEEN 1 AND 12000),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.admin_audit_log (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 actor_user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
 action text NOT NULL CHECK (char_length(action) BETWEEN 3 AND 100),
 target_user_id uuid REFERENCES auth.users(id) ON DELETE SET NULL,
 entity_type text NOT NULL CHECK (char_length(entity_type) BETWEEN 2 AND 60),
 entity_id text CHECK (entity_id IS NULL OR char_length(entity_id) <= 120),
 metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.user_reports (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 reporter_user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 reported_user_id uuid REFERENCES auth.users(id) ON DELETE SET NULL,
 category text NOT NULL CHECK (category IN ('harassment','impersonation','spam','copyright','unsafe_content','privacy','other')),
 description text NOT NULL CHECK (char_length(description) BETWEEN 10 AND 4000),
 content_reference text CHECK (content_reference IS NULL OR char_length(content_reference) <= 500),
 status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','reviewing','resolved','rejected')),
 moderator_note text CHECK (moderator_note IS NULL OR char_length(moderator_note) <= 2000),
 reviewed_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
 reviewed_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.user_suspensions (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 reason text NOT NULL CHECK (char_length(reason) BETWEEN 5 AND 1000),
 scope text NOT NULL DEFAULT 'platform' CHECK (scope IN ('platform','assistant','community')),
 created_by uuid NOT NULL REFERENCES auth.users(id) ON DELETE RESTRICT,
 expires_at timestamptz,
 revoked_at timestamptz,
 revoked_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
 created_at timestamptz NOT NULL DEFAULT now(),
 CHECK (expires_at IS NULL OR expires_at > created_at)
);
CREATE TABLE public.user_notifications (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 type text NOT NULL CHECK (type IN ('report_update','account_notice','system','direct_message')),
 title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 160),
 body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND 2000),
 data jsonb NOT NULL DEFAULT '{}'::jsonb,
 read_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.conversation_threads (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 user_a_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 user_b_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 last_message_at timestamptz,
 CONSTRAINT conversation_canonical_order CHECK (user_a_id < user_b_id),
 CONSTRAINT conversation_distinct_users CHECK (user_a_id <> user_b_id),
 CONSTRAINT conversation_unique_pair UNIQUE (user_a_id,user_b_id)
);
CREATE TABLE public.direct_messages (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 thread_id uuid NOT NULL REFERENCES public.conversation_threads(id) ON DELETE CASCADE,
 sender_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 recipient_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 body text NOT NULL DEFAULT '' CHECK (char_length(body) <= 8000),
 attachments jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(attachments)='array' AND jsonb_array_length(attachments)<=10),
 read_at timestamptz,
 edited_at timestamptz,
 deleted_for_sender_at timestamptz,
 deleted_for_recipient_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),
 CONSTRAINT message_content_present CHECK (char_length(trim(body)) > 0 OR jsonb_array_length(attachments) > 0),
 CONSTRAINT message_distinct_users CHECK (sender_id <> recipient_id)
);
CREATE TABLE public.user_blocks (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 blocker_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 blocked_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
 created_at timestamptz NOT NULL DEFAULT now(),
 CONSTRAINT user_blocks_distinct CHECK (blocker_id <> blocked_id),
 CONSTRAINT user_blocks_unique UNIQUE (blocker_id,blocked_id)
);
CREATE TABLE public.user_profiles (
 user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
 username text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9_.]{3,24}$'),
 display_name text NOT NULL DEFAULT 'Новый участник' CHECK (char_length(display_name) BETWEEN 2 AND 40),
 bio text NOT NULL DEFAULT '' CHECK (char_length(bio) <= 500),
 visibility text NOT NULL DEFAULT 'public' CHECK (visibility IN ('public','private')),
 show_in_directory boolean NOT NULL DEFAULT true,
 avatar_path text,
 created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE public.kati_realtime_voice_usage (
 user_id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
 hour_bucket timestamptz NOT NULL,
 hourly_sessions integer NOT NULL DEFAULT 0 CHECK (hourly_sessions >= 0),
 day_bucket date NOT NULL,
 daily_sessions integer NOT NULL DEFAULT 0 CHECK (daily_sessions >= 0),
 updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.ai_usage ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assistant_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.assistant_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_audit_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_suspensions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversation_threads ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.direct_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_blocks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.kati_realtime_voice_usage ENABLE ROW LEVEL SECURITY;

CREATE POLICY assistant_conversations_owner ON public.assistant_conversations
 FOR ALL TO authenticated USING (user_id=auth.uid()) WITH CHECK (user_id=auth.uid());
CREATE POLICY assistant_messages_owner ON public.assistant_messages
 FOR ALL TO authenticated USING (
  user_id=auth.uid() AND EXISTS (
   SELECT 1 FROM public.assistant_conversations c
   WHERE c.id=assistant_messages.conversation_id AND c.user_id=auth.uid()
  )
 ) WITH CHECK (
  user_id=auth.uid() AND EXISTS (
   SELECT 1 FROM public.assistant_conversations c
   WHERE c.id=assistant_messages.conversation_id AND c.user_id=auth.uid()
  )
 );
CREATE POLICY user_reports_read_own ON public.user_reports
 FOR SELECT TO authenticated USING (reporter_user_id=auth.uid());
CREATE POLICY user_reports_submit_own ON public.user_reports
 FOR INSERT TO authenticated WITH CHECK (reporter_user_id=auth.uid());
CREATE POLICY notifications_read_own ON public.user_notifications
 FOR SELECT TO authenticated USING (user_id=auth.uid());
CREATE POLICY threads_read_participant ON public.conversation_threads
 FOR SELECT TO authenticated USING (auth.uid()=user_a_id OR auth.uid()=user_b_id);
CREATE POLICY messages_read_participant ON public.direct_messages
 FOR SELECT TO authenticated USING (EXISTS (
  SELECT 1 FROM public.conversation_threads t
  WHERE t.id=direct_messages.thread_id AND (auth.uid()=t.user_a_id OR auth.uid()=t.user_b_id)
 ));
CREATE POLICY blocks_read_own ON public.user_blocks
 FOR SELECT TO authenticated USING (blocker_id=auth.uid());
CREATE POLICY community_profiles_read_visible ON public.user_profiles
 FOR SELECT TO authenticated USING (
  (visibility='public' AND show_in_directory=true) OR auth.uid()=user_id
 );

-- Match the live API boundary: no authenticated grants on server-managed records.
GRANT SELECT,INSERT,UPDATE,DELETE ON public.assistant_conversations,public.assistant_messages TO authenticated;
GRANT SELECT,INSERT ON public.user_reports TO authenticated;
GRANT SELECT ON public.user_notifications,public.conversation_threads,public.direct_messages,
 public.user_blocks,public.user_profiles TO authenticated;
GRANT INSERT,SELECT ON public.admin_audit_log TO service_role;
GRANT INSERT ON public.ai_usage TO service_role;
GRANT SELECT,INSERT,UPDATE,DELETE ON public.user_reports TO service_role;
GRANT SELECT,INSERT,UPDATE,DELETE ON public.user_suspensions,public.conversation_threads,
 public.direct_messages,public.user_blocks TO service_role;
GRANT SELECT,INSERT,UPDATE ON public.user_notifications,public.user_profiles TO service_role;
-- Live kati_realtime_voice_usage has no anon/authenticated DML grants and no service_role DML grant.
GRANT SELECT,INSERT,UPDATE,DELETE ON public.ai_usage,public.assistant_conversations,
 public.assistant_messages,public.admin_audit_log,public.user_reports,public.user_suspensions,
 public.user_notifications,public.conversation_threads,public.direct_messages,public.user_blocks,
 public.user_profiles,public.kati_realtime_voice_usage TO postgres;

-- Synthetic-only records, deliberately including a third identity to test participant isolation.
INSERT INTO auth.users(id) VALUES ('00000000-0000-4000-8000-000000000003');
INSERT INTO public.assistant_conversations(id,user_id,title) VALUES
 ('20000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001','A private assistant chat'),
 ('20000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000002','B private assistant chat');
INSERT INTO public.assistant_messages(conversation_id,user_id,role,content) VALUES
 ('20000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001','user','Synthetic message A'),
 ('20000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000002','user','Synthetic message B');
INSERT INTO public.user_reports(reporter_user_id,reported_user_id,category,description)
 VALUES ('00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002','spam','Synthetic report description');
INSERT INTO public.user_notifications(user_id,type,title,body) VALUES
 ('00000000-0000-4000-8000-000000000001','system','Fixture notice','Synthetic notification A'),
 ('00000000-0000-4000-8000-000000000002','system','Fixture notice','Synthetic notification B');
INSERT INTO public.conversation_threads(id,user_a_id,user_b_id) VALUES
 ('30000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002'),
 ('30000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000003');
INSERT INTO public.direct_messages(thread_id,sender_id,recipient_id,body) VALUES
 ('30000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002','A to B fixture message'),
 ('30000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000002','00000000-0000-4000-8000-000000000003','B to C fixture message');
INSERT INTO public.user_blocks(blocker_id,blocked_id) VALUES
 ('00000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000002');
INSERT INTO public.user_profiles(user_id,username,display_name,visibility,show_in_directory) VALUES
 ('00000000-0000-4000-8000-000000000001','fixture_a','Fixture A','public',true),
 ('00000000-0000-4000-8000-000000000002','fixture_b','Fixture B','private',false);
INSERT INTO public.ai_usage(request_id,user_id,endpoint,provider,model)
 VALUES ('40000000-0000-4000-8000-000000000001','00000000-0000-4000-8000-000000000001','chat','fixture','synthetic');
INSERT INTO public.admin_audit_log(actor_user_id,action,entity_type)
 VALUES ('00000000-0000-4000-8000-000000000001','fixture.audit','fixture');
INSERT INTO public.user_suspensions(user_id,reason,created_by)
 VALUES ('00000000-0000-4000-8000-000000000002','Synthetic moderation fixture','00000000-0000-4000-8000-000000000001');
INSERT INTO public.kati_realtime_voice_usage(user_id,hour_bucket,day_bucket)
 VALUES ('00000000-0000-4000-8000-000000000001',now(),current_date);
