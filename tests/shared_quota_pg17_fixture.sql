-- Disposable PostgreSQL 17 fixture for shared rate-limit admission tests.
-- Never apply this file to Supabase or any production database.

DO $$ BEGIN CREATE ROLE quota_test_service NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;

CREATE TABLE public.quota_rate_counters (
    policy_key text NOT NULL,
    subject_key text NOT NULL,
    window_start timestamptz NOT NULL,
    used_units bigint NOT NULL CHECK (used_units >= 0),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (policy_key, subject_key, window_start)
);

REVOKE ALL ON public.quota_rate_counters FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE ON public.quota_rate_counters TO quota_test_service;

CREATE OR REPLACE FUNCTION public.quota_test_try_consume(
    p_policy_key text,
    p_subject_key text,
    p_window_start timestamptz,
    p_limit bigint
)
RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
DECLARE
    v_used bigint;
BEGIN
    IF p_policy_key IS NULL OR p_policy_key !~ '^[a-z][a-z0-9_.-]{0,63}$'
       OR p_subject_key IS NULL OR length(p_subject_key) < 8 OR length(p_subject_key) > 128
       OR p_window_start IS NULL
       OR p_limit IS NULL OR p_limit < 1 OR p_limit > 1000000 THEN
        RAISE EXCEPTION 'invalid quota admission arguments' USING ERRCODE = '22023';
    END IF;

    INSERT INTO public.quota_rate_counters
        (policy_key, subject_key, window_start, used_units)
    VALUES (p_policy_key, p_subject_key, p_window_start, 1)
    ON CONFLICT (policy_key, subject_key, window_start)
    DO UPDATE SET
        used_units = public.quota_rate_counters.used_units + 1,
        updated_at = now()
    WHERE public.quota_rate_counters.used_units < p_limit
    RETURNING used_units INTO v_used;

    RETURN v_used IS NOT NULL;
END;
$$;

REVOKE ALL ON FUNCTION public.quota_test_try_consume(text,text,timestamptz,bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.quota_test_try_consume(text,text,timestamptz,bigint) TO quota_test_service;

INSERT INTO public.quota_rate_counters(policy_key, subject_key, window_start, used_units)
VALUES ('fixture.reset', 'synthetic-subject-0001', '2026-12-03T00:00:00Z', 0)
ON CONFLICT DO NOTHING;
