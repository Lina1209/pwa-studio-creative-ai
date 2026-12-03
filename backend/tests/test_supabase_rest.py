import unittest

from app.services.supabase_rest import service_role_headers


class ServiceRoleHeadersTests(unittest.TestCase):
    def test_new_secret_key_is_sent_only_as_apikey(self):
        headers = service_role_headers("sb_secret_example")
        self.assertEqual(headers["apikey"], "sb_secret_example")
        self.assertNotIn("Authorization", headers)

    def test_legacy_jwt_key_is_sent_as_apikey_and_bearer(self):
        key = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJzZXJ2aWNlX3JvbGUifQ.signature"
        headers = service_role_headers(key)
        self.assertEqual(headers["apikey"], key)
        self.assertEqual(headers["Authorization"], f"Bearer {key}")

    def test_prefer_can_be_omitted(self):
        headers = service_role_headers("sb_secret_example", prefer=None)
        self.assertNotIn("Prefer", headers)

    def test_blank_key_is_rejected(self):
        with self.assertRaises(ValueError):
            service_role_headers("  ")


if __name__ == "__main__":
    unittest.main()
