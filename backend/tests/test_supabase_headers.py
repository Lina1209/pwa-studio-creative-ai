import unittest

from app.core.config import Settings
from app.core.supabase import service_role_headers


class SupabaseServiceRoleHeaderTests(unittest.TestCase):
    def test_secret_api_key_is_not_sent_as_bearer_token(self):
        key = "sb_secret_example_not_a_real_credential"
        headers = service_role_headers(Settings(supabase_service_role_key=key))

        self.assertEqual(headers["apikey"], key)
        self.assertNotIn("Authorization", headers)
        self.assertEqual(headers["Content-Type"], "application/json")

    def test_legacy_service_role_jwt_is_sent_as_bearer_token(self):
        key = "eyJexample.legacy.jwt"
        headers = service_role_headers(Settings(supabase_service_role_key=key))

        self.assertEqual(headers["apikey"], key)
        self.assertEqual(headers["Authorization"], f"Bearer {key}")

    def test_headers_allow_minimal_response_and_auth_only_requests(self):
        key = "sb_secret_example_not_a_real_credential"
        headers = service_role_headers(
            Settings(supabase_service_role_key=key),
            prefer="return=minimal",
            include_content_type=False,
        )

        self.assertEqual(headers, {"apikey": key, "Prefer": "return=minimal"})


if __name__ == "__main__":
    unittest.main()
