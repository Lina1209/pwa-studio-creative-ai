"""Disposable PostgREST integration check for the reconciliation queue filter."""
from __future__ import annotations

import os
import time
from uuid import uuid4

import httpx
import psycopg
import jwt

DATABASE_URL = os.environ["DATABASE_URL"]
POSTGREST_URL = os.environ["POSTGREST_URL"].rstrip("/")
JWT_SECRET = os.environ["PGRST_JWT_SECRET"]


def main() -> None:
    unknown_id, cost_unknown_id, ordinary_id = (str(uuid4()) for _ in range(3))
    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE ROLE anon NOLOGIN")
            cur.execute("GRANT USAGE ON SCHEMA public TO anon")
            cur.execute("""
                CREATE TABLE public.generation_jobs (
                    id uuid PRIMARY KEY,
                    owner_id uuid NOT NULL,
                    kind text NOT NULL,
                    status text NOT NULL,
                    provider text,
                    model text,
                    settings jsonb NOT NULL DEFAULT '{}'::jsonb,
                    estimated_cost_usd numeric,
                    actual_cost_usd numeric,
                    currency text,
                    error_code text,
                    error_message text,
                    created_at timestamptz DEFAULT now(),
                    updated_at timestamptz DEFAULT now(),
                    completed_at timestamptz
                )
            """)
            cur.execute("GRANT SELECT ON public.generation_jobs TO anon")
            cur.executemany(
                """INSERT INTO public.generation_jobs
                   (id, owner_id, kind, status, settings, actual_cost_usd)
                   VALUES (%s, %s, %s, %s, %s::jsonb, %s)""",
                [
                    (unknown_id, str(uuid4()), "image", "processing",
                     '{"reconciliation_required":true,"submission_state":"unknown"}', None),
                    (cost_unknown_id, str(uuid4()), "music", "succeeded", '{}', None),
                    (ordinary_id, str(uuid4()), "speech", "failed",
                     '{"reconciliation_required":false}', 0.01),
                ],
            )
            cur.execute("NOTIFY pgrst, 'reload schema'")
        conn.commit()

    token = jwt.encode({"role": "anon", "exp": int(time.time()) + 300}, JWT_SECRET, algorithm="HS256")
    params = {
        "select": "id,status,settings,actual_cost_usd",
        "or": "(settings->>reconciliation_required.eq.true,and(status.eq.succeeded,actual_cost_usd.is.null))",
        "order": "updated_at.asc",
        "limit": "100",
    }
    response = None
    for _ in range(20):
        response = httpx.get(
            f"{POSTGREST_URL}/generation_jobs",
            params=params,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=10.0,
        )
        if response.status_code == 200:
            break
        time.sleep(1)
    response.raise_for_status()
    rows = response.json()
    returned = {row["id"] for row in rows}
    expected = {unknown_id, cost_unknown_id}
    if returned != expected:
        raise AssertionError(f"PostgREST JSONB OR filter mismatch: expected {expected}, got {returned}")
    print("PASS: PostgREST accepted the exact JSONB OR filter and returned only expected fixture rows.")


if __name__ == "__main__":
    main()
