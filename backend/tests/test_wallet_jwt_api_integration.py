"""Local-key JWT/API integration tests; no Supabase or provider network calls."""
from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from uuid import UUID

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

USER_A = "96000000-0000-0000-0000-000000000001"
USER_B = "96000000-0000-0000-0000-000000000002"


class _LocalJwks:
    def __init__(self, key):
        self.key = key

    def get_signing_key_from_jwt(self, token):
        return SimpleNamespace(key=self.key)


class WalletJwtApiIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public_key = cls.private_key.public_key()
        from app.core.config import Settings
        cls.settings = Settings(
            app_env="test",
            supabase_url="https://isolated-auth.test.invalid",
            supabase_service_role_key="fake-test-only",
            owner_user_id="97000000-0000-0000-0000-000000000001",
        )
        cls.issuer = cls.settings.supabase_url.rstrip("/") + "/auth/v1"

    def _token(self, *, subject=USER_A, expires=None, role="authenticated"):
        now = datetime.now(timezone.utc)
        return jwt.encode(
            {
                "sub": subject,
                "email": "creator@example.invalid",
                "role": role,
                "aud": "authenticated",
                "iss": self.issuer,
                "iat": now,
                "exp": expires or now + timedelta(minutes=5),
            },
            self.private_key,
            algorithm="RS256",
        )

    def _client(self):
        from app.main import app
        import app.main as main
        import app.services.auth as auth

        self._main_settings_patch = patch.object(main, "settings", self.settings)
        self._settings_patch = patch.object(auth, "get_settings", return_value=self.settings)
        self._jwks_patch = patch.object(auth, "_jwks_client", return_value=_LocalJwks(self.public_key))
        self._suspension_patch = patch.object(main, "ensure_user_not_suspended")
        self._paid_operation_patch = patch.object(main, "require_paid_operation")
        self._main_settings_patch.start()
        self._settings_patch.start()
        self._jwks_patch.start()
        self._suspension_patch.start()
        self._paid_operation_patch.start()
        self.addCleanup(self._suspension_patch.stop)
        self.addCleanup(self._paid_operation_patch.stop)
        self.addCleanup(self._main_settings_patch.stop)
        self.addCleanup(self._settings_patch.stop)
        self.addCleanup(self._jwks_patch.stop)
        return TestClient(app)

    def test_valid_signed_jwt_maps_to_its_subject_and_scopes_wallet(self):
        from app.services import credit_service

        token = self._token()
        response = httpx.Response(
            200, json=[{
                "lot_type": "purchased", "granted_credits": 10,
                "remaining_credits": 10, "reserved_credits": 0,
                "expires_at": None, "created_at": "2026-01-01T00:00:00Z",
            }],
            request=httpx.Request("GET", "https://isolated-auth.test.invalid/rest/v1/credit_lots"),
        )
        with patch("app.services.credit_service.httpx.get", return_value=response) as get:
            with self._client() as client:
                auth_response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
                self.assertEqual(auth_response.status_code, 200, auth_response.text)
                self.assertEqual(auth_response.json()["id"], USER_A)
                self.assertEqual(auth_response.json()["role"], "creator")

                # A caller-supplied user_id is ignored; the database query remains
                # scoped to the signed token subject, never the other account.
                balance = client.get(
                    f"/api/credits/balance?user_id={USER_B}",
                    headers={"Authorization": f"Bearer {token}"},
                )
                self.assertEqual(balance.status_code, 200, balance.text)
                self.assertEqual(balance.json()["available_credits"], 10)
                self.assertEqual(get.call_args.kwargs["params"]["user_id"], f"eq.{USER_A}")

    def test_invalid_expired_and_service_role_tokens_are_rejected(self):
        with self._client() as client:
            invalid = client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
            self.assertEqual(invalid.status_code, 401)

            expired = client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {self._token(expires=datetime.now(timezone.utc) - timedelta(minutes=1))}"},
            )
            self.assertEqual(expired.status_code, 401)

            service_role = client.get(
                "/api/auth/me",
                headers={"Authorization": f"Bearer {self._token(role='service_role')}"},
            )
            self.assertEqual(service_role.status_code, 401)

            missing = client.get("/api/auth/me")
            self.assertEqual(missing.status_code, 401)

    def test_non_owner_cannot_invoke_refund_api(self):
        from app.services import credit_service

        token = self._token()
        with patch("app.services.credit_service.httpx.post") as rpc_post:
            with self._client() as client:
                response = client.post(
                    "/api/admin/credits/refunds",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "quote_id": "96000000-0000-0000-0000-000000000099",
                        "reason": "Test refund authorization boundary",
                        "idempotency_key": "jwt-non-owner-refund-001",
                    },
                )
                self.assertEqual(response.status_code, 403, response.text)
                rpc_post.assert_not_called()

    def test_database_timeout_blocks_image_estimate_before_quote_or_provider(self):
        from app.services import image_service

        token = self._token()
        with patch(
            "app.services.credit_service.httpx.get",
            side_effect=httpx.ConnectTimeout("simulated isolated DB timeout"),
        ), patch.object(image_service, "_rest") as quote_rest, patch.object(
            image_service, "generate_gemini_image"
        ) as gemini:
            with self._client() as client:
                response = client.post(
                    "/api/generation/image/estimate",
                    headers={"Authorization": f"Bearer {token}"},
                    json={
                        "prompt": "A sufficiently long prompt for a fail-closed test.",
                        "aspect_ratio": "1:1",
                        "image_size": "1K",
                    },
                )
                self.assertEqual(response.status_code, 503, response.text)
                quote_rest.assert_not_called()
                gemini.assert_not_called()


if __name__ == "__main__":
    unittest.main()
