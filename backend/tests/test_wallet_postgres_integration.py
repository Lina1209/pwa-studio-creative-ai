"""End-to-end wallet API test against the isolated PostgreSQL migration database.

The test routes FastAPI wallet and combined creative financial operations through
real PostgreSQL ledger functions. Only Supabase PostgREST transport, image
quote/job persistence, media upload, and Gemini itself are stubbed. No external
provider or Supabase request can be made by this test.
"""
from __future__ import annotations

import os
import time
import unittest
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
from fastapi.testclient import TestClient
from fastapi.encoders import jsonable_encoder


DATABASE_URL = os.getenv("WALLET_TEST_DATABASE_URL")
USER_A = "95000000-0000-0000-0000-000000000001"
USER_B = "95000000-0000-0000-0000-000000000002"
OWNER_ID = "95000000-0000-0000-0000-000000000003"
QUOTE_A = "95000000-0000-0000-0000-000000000011"
QUOTE_B = "95000000-0000-0000-0000-000000000012"
JOB_ID = "95000000-0000-0000-0000-000000000021"
ASSET_ID = "95000000-0000-0000-0000-000000000031"
PROMPT = "A cinematic landscape for an isolated wallet integration test."


@unittest.skipUnless(DATABASE_URL, "requires isolated WALLET_TEST_DATABASE_URL")
class WalletPostgresApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from psycopg.rows import dict_row

        cls.psycopg = psycopg
        cls.dict_row = dict_row
        cls._seed_database()

    @classmethod
    def _connect(cls):
        return cls.psycopg.connect(DATABASE_URL, row_factory=cls.dict_row)

    @classmethod
    def _seed_database(cls):
        with cls._connect() as conn:
            conn.execute(
                "insert into auth.users(id) values (%s), (%s), (%s) on conflict (id) do nothing",
                (USER_A, USER_B, OWNER_ID),
            )
            conn.execute(
                """
                select * from public.grant_studio_credits(
                    %s::uuid, 'admin_adjustment', 20, null,
                    'ci-wallet-integration-user-a', %s::uuid,
                    'ci-wallet-integration-grant-a'
                )
                """,
                (USER_A, USER_A),
            )
            # Paid generation defaults OFF in the migration chain. This isolated
            # integration fixture explicitly enables Gemini through the audited
            # RPC so the test can exercise the successful reservation path.
            conn.execute(
                """
                select * from public.update_studio_provider_budget(
                    'gemini', 5, 50, true, %s::uuid
                )
                """,
                (OWNER_ID,),
            )

    def _db_rpc(self, function_name: str, payload: dict):
        if function_name == "reserve_studio_credits":
            sql = """
                select * from public.reserve_studio_credits(
                    %s::uuid, %s::uuid, %s::uuid, %s::bigint,
                    %s::text, %s::text, %s::jsonb
                )
            """
            params = (
                payload["p_user_id"], payload["p_quote_id"],
                payload["p_idempotency_key"], payload["p_amount_credits"],
                payload["p_price_version"], payload["p_operation_type"],
                __import__("json").dumps(payload["p_operation_snapshot"]),
            )
        elif function_name == "finish_studio_credit_reservation":
            sql = """
                select * from public.finish_studio_credit_reservation(
                    %s::uuid, %s::text, %s::text
                )
            """
            params = (
                payload["p_quote_id"], payload["p_status"], payload.get("p_reason")
            )
        elif function_name == "refund_studio_credit_reservation":
            sql = """
                select * from public.refund_studio_credit_reservation(
                    %s::uuid, %s::uuid, %s::text, %s::text
                )
            """
            params = (
                payload["p_quote_id"], payload["p_actor_user_id"],
                payload["p_reason"], payload["p_idempotency_key"],
            )
        elif function_name == "reserve_creative_job_financials":
            sql = """
                select * from public.reserve_creative_job_financials(
                    %s::uuid, %s::uuid, %s::uuid, %s::uuid, %s::text,
                    %s::bigint, %s::text, %s::numeric, %s::text, %s::jsonb
                )
            """
            params = (
                payload["p_owner_id"], payload["p_generation_job_id"],
                payload["p_quote_id"], payload["p_idempotency_key"],
                payload["p_provider"], payload["p_estimated_credits"],
                payload["p_price_version"], payload["p_estimated_cost_usd"],
                payload["p_operation_type"], __import__("json").dumps(payload["p_operation_snapshot"]),
            )
        elif function_name == "finish_creative_job_financials":
            sql = """
                select * from public.finish_creative_job_financials(
                    %s::uuid, %s::text, %s::numeric, %s::text, %s::text
                )
            """
            params = (
                payload["p_quote_id"], payload["p_status"],
                payload.get("p_actual_cost_usd"), payload.get("p_note"),
                payload.get("p_cost_basis", "actual"),
            )
        else:
            raise AssertionError("Unexpected wallet RPC: " + function_name)

        with self._connect() as conn:
            conn.execute("set local role service_role")
            row = conn.execute(sql, params).fetchone()
            return [dict(row)] if row else []

    def setUp(self):
        self.rpc_errors = []

    def _rest_post(self, url, *, headers=None, json=None, timeout=None, **kwargs):
        request = httpx.Request("POST", str(url))
        function_name = str(url).rstrip("/").split("/")[-1]
        try:
            rows = self._db_rpc(function_name, json or {})
            return httpx.Response(200, json=jsonable_encoder(rows), request=request)
        except Exception as exc:
            message = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
            self.rpc_errors.append(f"{function_name}:{type(exc).__name__}:{message}")
            return httpx.Response(400, json={"message": message}, request=request)

    def _rest_get(self, url, *, headers=None, params=None, timeout=None, **kwargs):
        request = httpx.Request("GET", str(url))
        params = params or {}
        user_filter = params.get("user_id", "")
        if not user_filter.startswith("eq."):
            return httpx.Response(400, json={"message": "missing_user_scope"}, request=request)
        user_id = user_filter[3:]
        with self._connect() as conn:
            conn.execute("set local role service_role")
            if str(url).rstrip("/").endswith("/credit_lots"):
                rows = conn.execute(
                    """
                    select lot_type, granted_credits, remaining_credits,
                           reserved_credits, expires_at, created_at
                    from public.credit_lots
                    where user_id = %s::uuid and remaining_credits > 0
                      and (expires_at is null or expires_at > now())
                    order by expires_at asc nulls last, created_at asc
                    """,
                    (user_id,),
                ).fetchall()
            elif str(url).rstrip("/").endswith("/credit_ledger"):
                limit = min(max(int(params.get("limit", "50")), 1), 100)
                offset = max(int(params.get("offset", "0")), 0)
                rows = conn.execute(
                    """
                    select id, entry_type, amount_credits, description, metadata,
                           created_at, reservation_id
                    from public.credit_ledger
                    where user_id = %s::uuid
                    order by created_at desc, id desc
                    limit %s offset %s
                    """,
                    (user_id, limit, offset),
                ).fetchall()
            else:
                return httpx.Response(404, json={"message": "unexpected_table"}, request=request)
        return httpx.Response(200, json=jsonable_encoder([dict(row) for row in rows]), request=request)

    def _reconciliation_get(self, url, *, headers=None, params=None, timeout=None, **kwargs):
        request = httpx.Request("GET", str(url))
        params = params or {}
        cutoff = params.get("created_at", "lte.").removeprefix("lte.")
        if str(url).rstrip("/").endswith("/credit_reservations"):
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    select quote_id, user_id, amount_credits, status, operation_type, created_at
                    from public.credit_reservations
                    where status = %s and created_at <= %s::timestamptz
                    order by created_at asc limit %s
                    """,
                    ("reserved", cutoff, int(params.get("limit", 50))),
                ).fetchall()
            return httpx.Response(200, json=jsonable_encoder([dict(row) for row in rows]), request=request)
        if str(url).rstrip("/").endswith("/studio_spend_reservations"):
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    select quote_id, provider, owner_id, amount_usd, status, created_at, note
                    from public.studio_spend_reservations
                    where created_at <= %s::timestamptz
                    order by created_at asc limit %s
                    """,
                    (cutoff, int(params.get("limit", 50))),
                ).fetchall()
            return httpx.Response(200, json=jsonable_encoder([dict(row) for row in rows]), request=request)
        return httpx.Response(404, json={"message": "unexpected_reconciliation_table"}, request=request)

    def test_wallet_api_and_fake_gemini_use_real_postgres_ledger(self):
        from app.core.config import Settings
        from app.main import app, get_current_user
        from app.services.auth import StudioUser
        from app.services import image_service

        settings = Settings(
            app_env="test",
            gemini_api_key="fake-test-only",
            gemini_api_tier="paid",
            gemini_image_model="gemini-integration-test",
            supabase_url="http://supabase.test.invalid",
            supabase_service_role_key="fake-service-role-test-only",
            owner_user_id=OWNER_ID,
            owner_finance_execution_enabled=True,
        )

        def fake_image_rest(_settings, method, path, **kwargs):
            if method == "POST" and path == "image_generation_quotes":
                return []
            if method == "POST" and path == "rpc/consume_image_generation_quote":
                body = kwargs.get("body") or {}
                job_id = str(uuid4())
                with self._connect() as conn:
                    conn.execute(
                        """
                        insert into public.generation_jobs(
                            id, owner_id, kind, provider, model, status, prompt, settings,
                            estimated_cost_usd, currency, confirmation_required, confirmed_at
                        ) values (
                            %s::uuid, %s::uuid, 'image', 'gemini', 'gemini-integration-test',
                            'processing', %s, %s::jsonb, 0.067, 'USD', true, now()
                        )
                        """,
                        (job_id, body["p_owner_id"], body["p_prompt"], __import__("json").dumps({**body["p_settings"], "quote_id": body["p_quote_id"]})),
                    )
                return [{"generation_job_id": job_id, "estimated_cost_usd": 0.067}]
            if method == "PATCH" and path == "generation_jobs":
                job_filter = (kwargs.get("params") or {}).get("id", "")
                return [{"id": job_filter.removeprefix("eq.")}]
            if method == "PATCH" and path == "media_assets":
                return [{"id": ASSET_ID}]
            raise AssertionError(f"Unexpected image persistence call: {method} {path}")

        from app.services.image_provider import GeneratedImage

        app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=USER_A, email="user-a@example.invalid", role="creator"
        )
        try:
            with (
                patch("app.main.settings", settings),
                patch("app.services.auth.get_settings", return_value=settings),
                # Owner audit fail-closed behavior is covered in dedicated tests;
                # this integration focuses on the real PostgreSQL credit ledger.
                patch("app.main.audit_owner_access"),
                patch("app.main.ensure_user_not_suspended"),
                patch("app.main.require_paid_operation"),
                patch("app.services.credit_service.httpx.post", side_effect=self._rest_post),
                patch("app.services.credit_service.httpx.get", side_effect=self._rest_get),
                patch.object(image_service, "_rest", side_effect=fake_image_rest),
                patch.object(image_service, "generate_gemini_image",
                             return_value=GeneratedImage(b"fake-png-bytes", "image/png", "fake-gemini")) as gemini_stub,
                patch.object(image_service, "upload_media", return_value={
                    "id": ASSET_ID, "file_name": "integration.png",
                    "file_type": "image/png", "metadata": {},
                }) as upload_stub,
            ):
                with TestClient(app) as client:
                    estimate = client.post(
                        "/api/generation/image/estimate",
                        json={"prompt": PROMPT, "aspect_ratio": "1:1", "image_size": "1K"},
                    )
                    self.assertEqual(estimate.status_code, 200, estimate.text)
                    self.assertEqual(estimate.json()["estimated_credits"], 7)
                    self.assertTrue(estimate.json()["credits_sufficient"])
                    quote_id = estimate.json()["quote_id"]
                    UUID(quote_id)

                    generated = client.post(
                        "/api/generation/image",
                        json={
                            "prompt": PROMPT, "aspect_ratio": "1:1", "image_size": "1K",
                            "quote_id": quote_id, "confirm_provider_charge": True,
                        },
                    )
                    self.assertEqual(generated.status_code, 201, f"{generated.text}; RPC diagnostics: {self.rpc_errors}")
                    self.assertEqual(generated.json()["credits_charged"], 7)
                    self.assertEqual(generated.json()["asset_id"], ASSET_ID)
                    gemini_stub.assert_called_once()
                    upload_stub.assert_called_once()

                    balance_a = client.get("/api/credits/balance")
                    self.assertEqual(balance_a.status_code, 200, balance_a.text)
                    self.assertEqual(balance_a.json()["available_credits"], 13)
                    self.assertEqual(balance_a.json()["reserved_credits"], 0)

                    ledger_a = client.get("/api/credits/ledger")
                    self.assertEqual(ledger_a.status_code, 200, ledger_a.text)
                    self.assertEqual(
                        {row["entry_type"] for row in ledger_a.json()},
                        {"grant", "reserve", "spend"},
                    )

                    # Refund only after the settled generation. The RPC executes
                    # against the real migrated PostgreSQL function and tables.
                    app.dependency_overrides[get_current_user] = lambda: StudioUser(
                        user_id=OWNER_ID, email="owner@example.invalid", role="admin",
                        assurance_level="aal2", mfa_verified_at=int(time.time())
                    )
                    refund_payload = {
                        "quote_id": quote_id,
                        "reason": "CI integration refund verification",
                        "idempotency_key": "ci-refund-wallet-integration-001",
                    }
                    refund = client.post("/api/admin/credits/refunds", json=refund_payload)
                    self.assertEqual(refund.status_code, 200, refund.text)
                    refund_id = refund.json()["id"]
                    retry = client.post("/api/admin/credits/refunds", json=refund_payload)
                    self.assertEqual(retry.status_code, 200, retry.text)
                    self.assertEqual(retry.json()["id"], refund_id)
                    conflict_payload = {**refund_payload, "reason": "Different audit reason"}
                    conflict = client.post("/api/admin/credits/refunds", json=conflict_payload)
                    self.assertEqual(conflict.status_code, 409, conflict.text)
                    # The admin actor is separate from the refunded account.
                    app.dependency_overrides[get_current_user] = lambda: StudioUser(
                        user_id=USER_A, email="user-a@example.invalid", role="creator"
                    )
                    balance_refunded = client.get("/api/credits/balance")
                    self.assertEqual(balance_refunded.status_code, 200, balance_refunded.text)
                    self.assertEqual(balance_refunded.json()["available_credits"], 20)
                    refund_ledger = client.get("/api/credits/ledger")
                    self.assertEqual(refund_ledger.status_code, 200, refund_ledger.text)
                    self.assertEqual(sum(row["entry_type"] == "refund" for row in refund_ledger.json()), 1)

                    # Simulate a provider-side timeout after the request begins.
                    # It is deliberately ambiguous: the credit hold must remain open.
                    app.dependency_overrides[get_current_user] = lambda: StudioUser(
                        user_id=USER_A, email="user-a@example.invalid", role="creator"
                    )
                    uncertain_estimate = client.post(
                        "/api/generation/image/estimate",
                        json={"prompt": PROMPT, "aspect_ratio": "1:1", "image_size": "1K"},
                    )
                    self.assertEqual(uncertain_estimate.status_code, 200, uncertain_estimate.text)
                    uncertain_quote = uncertain_estimate.json()["quote_id"]
                    from app.services.image_provider import ImageProviderError
                    with patch.object(
                        image_service, "generate_gemini_image",
                        side_effect=ImageProviderError("simulated ambiguous provider timeout", status_code=503),
                    ) as ambiguous_gemini:
                        uncertain = client.post(
                            "/api/generation/image",
                            json={
                                "prompt": PROMPT, "aspect_ratio": "1:1", "image_size": "1K",
                                "quote_id": uncertain_quote, "confirm_provider_charge": True,
                            },
                        )
                    self.assertEqual(uncertain.status_code, 503, uncertain.text)
                    ambiguous_gemini.assert_called_once()
                    with self._connect() as conn:
                        held = conn.execute(
                            "select status, amount_credits from public.credit_reservations where quote_id = %s::uuid",
                            (uncertain_quote,),
                        ).fetchone()
                    self.assertIsNotNone(held)
                    self.assertEqual(held["status"], "reserved")
                    self.assertEqual(held["amount_credits"], 7)
                    with self._connect() as conn:
                        conn.execute(
                            "update public.credit_reservations set created_at = now() - interval '1 hour' where quote_id = %s::uuid",
                            (uncertain_quote,),
                        )
                        conn.execute(
                            "update public.studio_spend_reservations set created_at = now() - interval '1 hour' where quote_id = %s::uuid",
                            (uncertain_quote,),
                        )
                    app.dependency_overrides[get_current_user] = lambda: StudioUser(
                        user_id=OWNER_ID, email="owner@example.invalid", role="admin",
                        assurance_level="aal2", mfa_verified_at=int(time.time())
                    )
                    from app.services import financial_reconciliation_service
                    with patch(
                        "app.services.financial_reconciliation_service.httpx.get",
                        side_effect=self._reconciliation_get,
                    ):
                        reconciliation = client.get("/api/admin/financial-reconciliation?stale_after_minutes=5")
                    self.assertEqual(reconciliation.status_code, 200, reconciliation.text)
                    self.assertTrue(reconciliation.json()["read_only"])
                    candidates = reconciliation.json()["items"]
                    candidate = next((row for row in candidates if row["quote_id"] == uncertain_quote), None)
                    self.assertIsNotNone(candidate, reconciliation.text)
                    self.assertEqual(candidate["credit_status"], "reserved")
                    self.assertEqual(candidate["review_reason"], "provider_outcome_uncertain")
                    self.assertEqual(candidate["provider_status"], "uncertain")
                    with self._connect() as conn:
                        still_held = conn.execute(
                            "select status from public.credit_reservations where quote_id = %s::uuid",
                            (uncertain_quote,),
                        ).fetchone()
                    self.assertEqual(still_held["status"], "reserved")

                    # Restore creator identity before cross-account isolation checks.
                    app.dependency_overrides[get_current_user] = lambda: StudioUser(
                        user_id=USER_A, email="user-a@example.invalid", role="creator"
                    )

                    # Change only the authenticated principal. The request cannot
                    # supply another user's ID, and the second user has no balance.
                    app.dependency_overrides[get_current_user] = lambda: StudioUser(
                        user_id=USER_B, email="user-b@example.invalid", role="creator"
                    )
                    balance_b = client.get("/api/credits/balance")
                    self.assertEqual(balance_b.status_code, 200, balance_b.text)
                    self.assertEqual(balance_b.json()["available_credits"], 0)
                    self.assertEqual(balance_b.json()["reserved_credits"], 0)

                    estimate_b = client.post(
                        "/api/generation/image/estimate",
                        json={"prompt": PROMPT, "aspect_ratio": "1:1", "image_size": "1K"},
                    )
                    self.assertEqual(estimate_b.status_code, 200, estimate_b.text)
                    self.assertFalse(estimate_b.json()["credits_sufficient"])
                    quote_b = estimate_b.json()["quote_id"]

                    denied = client.post(
                        "/api/generation/image",
                        json={
                            "prompt": PROMPT, "aspect_ratio": "1:1", "image_size": "1K",
                            "quote_id": quote_b, "confirm_provider_charge": True,
                        },
                    )
                    self.assertEqual(denied.status_code, 402, denied.text)
                    gemini_stub.assert_called_once()
                    upload_stub.assert_called_once()

                    ledger_b = client.get("/api/credits/ledger")
                    self.assertEqual(ledger_b.status_code, 200, ledger_b.text)
                    self.assertEqual(ledger_b.json(), [])
        finally:
            app.dependency_overrides.pop(get_current_user, None)


if __name__ == "__main__":
    unittest.main()
