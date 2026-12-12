import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services import auth
from app.services.auth import StudioUser


OWNER_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
CREATOR_ID = "123e4567-e89b-12d3-a456-426614174000"


class OwnerAccessDependencyTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            owner_user_id=OWNER_ID,
            owner_email="owner@example.com",
        )
        patcher = patch.object(auth, "get_settings", return_value=self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_owner_uuid_can_enter_owner_workspace(self):
        owner = StudioUser(OWNER_ID, "owner@example.com", "admin", "aal1")
        self.assertIs(auth.require_owner_workspace(owner), owner)

    def test_creator_cannot_enter_owner_workspace(self):
        creator = StudioUser(CREATOR_ID, "creator@example.com", "creator", "aal2")
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_workspace(creator)
        self.assertEqual(error.exception.status_code, 403)

    def test_email_admin_fallback_does_not_grant_owner_workspace_when_uuid_missing(self):
        self.settings.owner_user_id = None
        email_admin = StudioUser(OWNER_ID, "owner@example.com", "admin", "aal2")
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_workspace(email_admin)
        self.assertEqual(error.exception.status_code, 403)

    def test_finance_office_requires_mfa_assurance_aal2(self):
        owner = StudioUser(OWNER_ID, "owner@example.com", "admin", "aal1")
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_finance(owner)
        self.assertEqual(error.exception.status_code, 403)

    @patch("app.services.auth.time.time", return_value=2_000_000_000)
    def test_owner_with_recent_aal2_second_factor_can_access_finance(self, clock):
        owner = StudioUser(OWNER_ID, "owner@example.com", "admin", "aal2", 1_999_999_900)
        self.assertIs(auth.require_owner_finance(owner), owner)

    @patch("app.services.auth.time.time", return_value=2_000_000_000)
    def test_stale_mfa_proof_is_rejected(self, clock):
        owner = StudioUser(OWNER_ID, "owner@example.com", "admin", "aal2", 1_999_999_000)
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_finance(owner)
        self.assertEqual(error.exception.status_code, 403)

    @patch("app.services.auth.time.time", return_value=2_000_000_000)
    def test_future_mfa_proof_outside_clock_skew_is_rejected(self, clock):
        owner = StudioUser(OWNER_ID, "owner@example.com", "admin", "aal2", 2_000_000_100)
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_finance(owner)
        self.assertEqual(error.exception.status_code, 403)

    @patch("app.services.auth.time.time", return_value=2_000_000_000)
    def test_aal2_without_second_factor_timestamp_is_rejected(self, clock):
        owner = StudioUser(OWNER_ID, "owner@example.com", "admin", "aal2")
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_finance(owner)
        self.assertEqual(error.exception.status_code, 403)

    def test_generic_admin_without_owner_uuid_match_is_denied(self):
        generic_admin = StudioUser(CREATOR_ID, "admin@example.com", "admin", "aal2")
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_workspace(generic_admin)
        self.assertEqual(error.exception.status_code, 403)


if __name__ == "__main__":
    unittest.main()
