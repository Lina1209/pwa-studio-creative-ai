"""HTTP-level Pixel preview contract tests with local JWT keys and no network calls."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient


USER_ID = "98000000-0000-0000-0000-000000000001"


class _LocalJwks:
    def __init__(self, key):
        self.key = key

    def get_signing_key_from_jwt(self, token):
        return SimpleNamespace(key=self.key)


class PixelPreviewApiIntegrationTests(TestCase):
    @classmethod
    def setUpClass(cls):
        from app.core.config import Settings

        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        cls.public_key = cls.private_key.public_key()
        cls.settings = Settings(
            app_env="test",
            supabase_url="https://pixel-auth.test.invalid",
            owner_user_id="97000000-0000-0000-0000-000000000001",
        )
        cls.issuer = cls.settings.supabase_url.rstrip("/") + "/auth/v1"

    def _token(self):
        now = datetime.now(timezone.utc)
        return jwt.encode(
            {
                "sub": USER_ID,
                "email": "pixel-creator@example.invalid",
                "role": "authenticated",
                "aud": "authenticated",
                "iss": self.issuer,
                "iat": now,
                "exp": now + timedelta(minutes=5),
            },
            self.private_key,
            algorithm="RS256",
        )

    @contextmanager
    def _client(self, *, enabled: bool):
        from app import main as api_main
        from app.core.config import Settings
        import app.services.auth as auth

        settings = Settings(
            app_env="test",
            supabase_url=self.settings.supabase_url,
            owner_user_id=self.settings.owner_user_id,
            pixel_preview_enabled=enabled,
        )
        with ExitStack() as stack:
            stack.enter_context(patch.object(api_main, "settings", settings))
            stack.enter_context(patch.object(auth, "get_settings", return_value=settings))
            stack.enter_context(
                patch.object(auth, "_jwks_client", return_value=_LocalJwks(self.public_key))
            )
            suspension_check = stack.enter_context(
                patch.object(api_main, "ensure_user_not_suspended")
            )
            content_check = stack.enter_context(patch.object(api_main, "check_content"))
            with TestClient(api_main.app) as client:
                yield client, suspension_check, content_check

    def test_preview_requires_a_valid_signed_in_user(self):
        with self._client(enabled=True) as (client, suspension_check, content_check):
            response = client.post(
                "/api/pixel/preview",
                json={"workspace_id": "editor", "action": "check", "user_goal": "Проверить монтаж"},
            )
        self.assertEqual(response.status_code, 401, response.text)
        suspension_check.assert_not_called()
        content_check.assert_not_called()

    def test_default_off_preview_returns_404_after_authentication(self):
        token = self._token()
        with self._client(enabled=False) as (client, suspension_check, content_check):
            response = client.post(
                "/api/pixel/preview",
                headers={"Authorization": f"Bearer {token}"},
                json={"workspace_id": "movie", "action": "create", "user_goal": "Подготовить сценарий"},
            )
        self.assertEqual(response.status_code, 404, response.text)
        suspension_check.assert_not_called()
        content_check.assert_not_called()

    def test_enabled_preview_returns_only_a_non_executing_plan(self):
        token = self._token()
        with self._client(enabled=True) as (client, suspension_check, content_check):
            response = client.post(
                "/api/pixel/preview",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "workspace_id": "movie",
                    "action": "create",
                    "user_goal": "Подготовить структуру короткого фильма",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertEqual(result["mode"], "preview_only")
        self.assertEqual(result["workspace_id"], "movie")
        self.assertEqual(result["action"], "create")
        self.assertTrue(result["requires_user_confirmation"])
        self.assertFalse(result["execution_available"])
        self.assertFalse(result["side_effects"])
        self.assertFalse(result["file_access_enabled"])
        self.assertFalse(result["database_write_enabled"])
        self.assertFalse(result["external_calls_enabled"])
        suspension_check.assert_called_once()
        content_check.assert_called_once_with("Подготовить структуру короткого фильма")


if __name__ == "__main__":
    import unittest

    unittest.main()
