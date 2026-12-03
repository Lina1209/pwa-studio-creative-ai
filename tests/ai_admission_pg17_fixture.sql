-- Disposable PostgreSQL 17 fixture for AI admission reservation lifecycle tests.
-- Synthetic schema only. NEVER apply to Supabase or production.

CREATE TABLE public.ai_quota_accounts (
    subject_key text PRIMARY KEY,
    quota_limit bigint NOT NULL CHECK (quota_limit >= 0),
    reserved_units bigint NOT NULL DEFAULT 0 CHECK (reserved_units >= 0),
    consumed_units bigint NOT NULL DEFAULT 0 CHECK (consumed_units >= 0)
);

CREATE TABLE public.ai_quota_reservations (
    reservation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    subject_key text NOT NULL REFERENCES public.ai_quota_accounts(subject_key),
    idempotency_key text NOT NULL,
    reserved_units bigint NOT NULL CHECK (reserved_units > 0),
    actual_units bigint,
    state text NOT NULL CHECK (state IN ('reserved','settled','released')),
    created_at timestamptz NOT NULL DEFAULT now(),
    settled_at timestamptz,
    UNIQUE (subject_key, idempotency_key)
);

CREATE OR REPLACE FUNCTION public.test_reserve_ai_quota(
    p_subject_key text, p_idempotency_key text, p_units bigint, p_quota_limit bigint
) RETURNS TABLE(admitted boolean, reservation_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE v_account public.ai_quota_accounts%ROWTYPE;
DECLARE v_existing public.ai_quota_reservations%ROWTYPE;
BEGIN
    IF p_subject_key IS NULL OR length(p_subject_key) < 8 OR length(p_subject_key) > 128
       OR p_idempotency_key IS NULL OR length(p_idempotency_key) < 8 OR length(p_idempotency_key) > 128
       OR p_units IS NULL OR p_units < 1 OR p_units > 1000000
       OR p_quota_limit IS NULL OR p_quota_limit < 1 OR p_quota_limit > 100000000 THEN
        RAISE EXCEPTION 'invalid reservation arguments' USING ERRCODE='22023';
    END IF;
    INSERT INTO public.ai_quota_accounts(subject_key, quota_limit)
    VALUES (p_subject_key, p_quota_limit)
    ON CONFLICT (subject_key) DO NOTHING;
    SELECT * INTO v_account FROM public.ai_quota_accounts
      WHERE subject_key=p_subject_key FOR UPDATE;
    IF v_account.quota_limit <> p_quota_limit THEN
        RAISE EXCEPTION 'quota policy mismatch' USING ERRCODE='22023';
    END IF;
    SELECT * INTO v_existing FROM public.ai_quota_reservations
      WHERE subject_key=p_subject_key AND idempotency_key=p_idempotency_key;
    IF FOUND THEN
        IF v_existing.reserved_units <> p_units THEN
            RAISE EXCEPTION 'idempotency payload mismatch' USING ERRCODE='22023';
        END IF;
        RETURN QUERY SELECT v_existing.state IN ('reserved','settled'), v_existing.reservation_id;
        RETURN;
    END IF;
    IF v_account.reserved_units + v_account.consumed_units + p_units > v_account.quota_limit THEN
        RETURN QUERY SELECT false, NULL::uuid;
        RETURN;
    END IF;
    INSERT INTO public.ai_quota_reservations(subject_key,idempotency_key,reserved_units,state)
    VALUES (p_subject_key,p_idempotency_key,p_units,'reserved')
    RETURNING ai_quota_reservations.reservation_id INTO v_existing.reservation_id;
    UPDATE public.ai_quota_accounts SET reserved_units=reserved_units+p_units
      WHERE subject_key=p_subject_key;
    RETURN QUERY SELECT true, v_existing.reservation_id;
END; $$;

CREATE OR REPLACE FUNCTION public.test_settle_ai_quota(
    p_reservation_id uuid, p_actual_units bigint
) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
DECLARE v_res public.ai_quota_reservations%ROWTYPE;
BEGIN
    IF p_reservation_id IS NULL OR p_actual_units IS NULL OR p_actual_units < 0 OR p_actual_units > 1000000 THEN
        RAISE EXCEPTION 'invalid settlement arguments' USING ERRCODE='22023';
    END IF;
    SELECT * INTO v_res FROM public.ai_quota_reservations
      WHERE reservation_id=p_reservation_id FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'reservation not found' USING ERRCODE='P0002'; END IF;
    IF v_res.state='settled' THEN
        IF v_res.actual_units <> p_actual_units THEN
            RAISE EXCEPTION 'settlement replay mismatch' USING ERRCODE='22023';
        END IF;
        RETURN true;
    END IF;
    IF v_res.state <> 'reserved' OR p_actual_units > v_res.reserved_units THEN
        RAISE EXCEPTION 'invalid reservation state or actual usage' USING ERRCODE='22023';
    END IF;
    UPDATE public.ai_quota_accounts
      SET reserved_units=reserved_units-v_res.reserved_units,
          consumed_units=consumed_units+p_actual_units
      WHERE subject_key=v_res.subject_key;
    UPDATE public.ai_quota_reservations
      SET state='settled', actual_units=p_actual_units, settled_at=now()
      WHERE reservation_id=p_reservation_id;
    RETURN true;
END; $$;

REVOKE ALL ON public.ai_quota_accounts, public.ai_quota_reservations FROM PUBLIC;
REVOKE ALL ON FUNCTION public.test_reserve_ai_quota(text,text,bigint,bigint) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.test_settle_ai_quota(uuid,bigint) FROM PUBLIC;
