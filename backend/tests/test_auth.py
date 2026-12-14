import unittest
from types import SimpleNamespace
import time
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.services import auth


USER_ID = "123e4567-e89b-12d3-a456-426614174000"
OWNER_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class AuthVerificationTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            owner_user_id=OWNER_ID,
            owner_email="owner@example.com",
            owner_finance_execution_enabled=False,
        )
        self.credentials = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials="signed.jwt.token",
        )
        self.key_client = SimpleNamespace(
            get_signing_key_from_jwt=lambda token: SimpleNamespace(key="public-key")
        )
        self.decode = patch.object(
            auth.jwt,
            "decode",
            return_value={
                "sub": USER_ID,
                "email": "member@example.com",
                "role": "authenticated",
            },
        )
        self.decode_mock = self.decode.start()
        self.addCleanup(self.decode.stop)
        self.settings_patch = patch.object(auth, "get_settings", return_value=self.settings)
        self.settings_patch.start()
        self.addCleanup(self.settings_patch.stop)
        self.jwks_patch = patch.object(auth, "_jwks_client", return_value=self.key_client)
        self.jwks_patch.start()
        self.addCleanup(self.jwks_patch.stop)

    def test_valid_authenticated_user(self):
        user = auth.get_current_user(self.credentials)
        self.assertEqual(user.user_id, USER_ID)
        self.assertEqual(user.role, "creator")
        self.decode_mock.assert_called_once()

    def test_owner_uuid_gets_admin_role(self):
        self.decode_mock.return_value["sub"] = OWNER_ID
        user = auth.get_current_user(self.credentials)
        self.assertEqual(user.role, "admin")

    def test_non_authenticated_jwt_role_is_rejected(self):
        self.decode_mock.return_value["role"] = "service_role"
        with self.assertRaises(HTTPException) as error:
            auth.get_current_user(self.credentials)
        self.assertEqual(error.exception.status_code, 401)

    def test_non_uuid_subject_is_rejected(self):
        self.decode_mock.return_value["sub"] = "not-a-uuid"
        with self.assertRaises(HTTPException) as error:
            auth.get_current_user(self.credentials)
        self.assertEqual(error.exception.status_code, 401)

    def test_noncanonical_uppercase_uuid_subject_is_rejected(self):
        self.decode_mock.return_value["sub"] = USER_ID.upper()
        with self.assertRaises(HTTPException) as error:
            auth.get_current_user(self.credentials)
        self.assertEqual(error.exception.status_code, 401)

    def test_jwt_signature_failure_is_rejected(self):
        self.decode_mock.side_effect = auth.jwt.InvalidSignatureError("bad signature")
        with self.assertRaises(HTTPException) as error:
            auth.get_current_user(self.credentials)
        self.assertEqual(error.exception.status_code, 401)

    def test_jwks_unavailable_fails_closed(self):
        self.key_client.get_signing_key_from_jwt = lambda token: (_ for _ in ()).throw(
            RuntimeError("JWKS unavailable")
        )
        with self.assertRaises(HTTPException) as error:
            auth.get_current_user(self.credentials)
        self.assertEqual(error.exception.status_code, 503)

    def test_jwt_decode_pins_expected_issuer_audience_and_algorithms(self):
        auth.get_current_user(self.credentials)
        kwargs = self.decode_mock.call_args.kwargs
        self.assertEqual(kwargs["algorithms"], ["ES256", "RS256"])
        self.assertEqual(kwargs["audience"], "authenticated")
        self.assertEqual(kwargs["issuer"], "https://example.supabase.co/auth/v1")
        self.assertEqual(
            kwargs["options"]["require"],
            ["exp", "sub", "iss", "aud", "role"],
        )

    def test_oversized_token_is_rejected_before_jwks_lookup(self):
        self.key_client.get_signing_key_from_jwt = lambda token: self.fail(
            "JWKS lookup must not run for oversized tokens"
        )
        oversized = HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials="x" * (auth.MAX_BEARER_TOKEN_LENGTH + 1),
        )
        with self.assertRaises(HTTPException) as error:
            auth.get_current_user(oversized)
        self.assertEqual(error.exception.status_code, 401)


    def test_mfa_claims_are_extracted_only_from_supported_second_factors(self):
        now = int(time.time())
        self.decode_mock.return_value.update({
            "aal": "aal2",
            "amr": [
                {"method": "password", "timestamp": now},
                {"method": "totp", "timestamp": now - 20},
            ],
        })
        user = auth.get_current_user(self.credentials)
        self.assertEqual(user.assurance_level, "aal2")
        self.assertEqual(user.mfa_verified_at, now - 20)

    def test_owner_workspace_requires_configured_immutable_uuid(self):
        user = auth.StudioUser(user_id=OWNER_ID, email="owner@example.com", role="admin")
        auth.require_owner_workspace(user)
        self.settings.owner_user_id = None
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_workspace(user)
        self.assertEqual(error.exception.status_code, 403)

    def test_finance_requires_fresh_aal2_second_factor(self):
        user = auth.StudioUser(
            user_id=OWNER_ID, email="owner@example.com", role="admin",
            assurance_level="aal2", mfa_verified_at=int(time.time()),
        )
        auth.require_owner_finance(user)
        stale = auth.StudioUser(
            user_id=OWNER_ID, email="owner@example.com", role="admin",
            assurance_level="aal2", mfa_verified_at=int(time.time()) - 601,
        )
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_finance(stale)
        self.assertEqual(error.exception.status_code, 403)


    def test_financial_execution_is_disabled_until_separately_approved(self):
        user = auth.StudioUser(
            user_id=OWNER_ID, email="owner@example.com", role="admin",
            assurance_level="aal2", mfa_verified_at=int(time.time()),
        )
        with self.assertRaises(HTTPException) as error:
            auth.require_owner_finance_execution(user)
        self.assertEqual(error.exception.status_code, 403)
        self.settings.owner_finance_execution_enabled = True
        self.assertIs(auth.require_owner_finance_execution(user), user)

    def test_legacy_email_admin_fallback_remains_when_uuid_not_configured(self):
        self.settings.owner_user_id = None
        self.settings.owner_email = "member@example.com"
        user = auth.get_current_user(self.credentials)
        self.assertEqual(user.role, "admin")


if __name__ == "__main__":
    unittest.main()
