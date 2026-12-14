import unittest
import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main
from app.services.auth import StudioUser, get_current_user
from app.core.config import Settings

OWNER = "11111111-1111-4111-8111-111111111111"
CREATOR = "22222222-2222-4222-8222-222222222222"


class KlingAccountBalanceApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_requires_owner_role(self):
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=CREATOR, email="creator@example.invalid", role="creator"
        )
        response = self.client.get("/api/admin/kling/account-balance")
        self.assertEqual(response.status_code, 403)

    @patch.object(main, "get_kling_account_balance", return_value={
        "provider": "kling", "packages": [], "fetched_at": "2026-12-14T00:00:00+00:00"
    })
    def test_owner_can_read_balance_without_cache_headers(self, get_balance):
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=OWNER, email="owner@example.invalid", role="admin",
            assurance_level="aal2", mfa_verified_at=int(time.time()),
        )
        with patch("app.services.auth.get_settings", return_value=Settings(
            app_env="test", supabase_url="https://isolated.test.invalid", owner_user_id=OWNER
        )), patch.object(main, "audit_owner_access") as audit:
            response = self.client.get("/api/admin/kling/account-balance")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["provider"], "kling")
        self.assertEqual(response.headers["cache-control"], "no-store")
        audit.assert_called_once_with(main.settings, OWNER, "owner.finance.read", "provider_balances")
        get_balance.assert_called_once()

    def test_route_does_not_work_without_authentication(self):
        from app.core.config import Settings
        with patch("app.services.auth.get_settings", return_value=Settings(
            supabase_url="https://example.supabase.co"
        )):
            response = self.client.get("/api/admin/kling/account-balance")
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
