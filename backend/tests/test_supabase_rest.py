import unittest

from app.services.supabase_rest import service_role_headers


class ServiceRoleHeadersTests(unittest.TestCase):
    def test_opaque_secret_key_is_only_sent_as_apikey(self):
        key = "sb_secret_example_not_a_real_credential"
        headers = service_role_headers(key)
        self.assertEqual(headers["apikey"], key)
        self.assertNotIn("Authorization", headers)
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(headers["Prefer"], "return=representation")

    def test_legacy_jwt_key_is_sent_as_bearer_and_apikey(self):
        key = "eyJhbGci.eyJzdWI.abc123"
        headers = service_role_headers(key)
        self.assertEqual(headers["apikey"], key)
        self.assertEqual(headers["Authorization"], f"Bearer {key}")

    def test_malformed_jwt_prefix_is_not_sent_as_bearer(self):
        key = "eyJ_not_a_jwt"
        headers = service_role_headers(key)
        self.assertEqual(headers["apikey"], key)
        self.assertNotIn("Authorization", headers)

    def test_prefer_can_be_omitted_for_auth_admin_requests(self):
        headers = service_role_headers("sb_secret_example", prefer=None)
        self.assertNotIn("Prefer", headers)

    def test_empty_key_is_rejected(self):
        with self.assertRaises(ValueError):
            service_role_headers("   ")


if __name__ == "__main__":
    unittest.main()
