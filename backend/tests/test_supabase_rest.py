import unittest

from app.services.supabase_rest import service_role_headers


class SupabaseRestHeaderTests(unittest.TestCase):
    def test_legacy_service_role_jwt_uses_bearer_and_apikey(self):
        key = "eyJhbGciOiJIUzI1NiJ9.payload.signature"
        headers = service_role_headers(key)
        self.assertEqual(headers["apikey"], key)
        self.assertEqual(headers["Authorization"], "Bearer " + key)
        self.assertEqual(headers["Prefer"], "return=representation")

    def test_opaque_secret_key_is_never_sent_as_bearer(self):
        key = "sb_secret_example_only"
        headers = service_role_headers(key, prefer=None)
        self.assertEqual(headers["apikey"], key)
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("Prefer", headers)

    def test_blank_key_fails_closed(self):
        with self.assertRaises(ValueError):
            service_role_headers("   ")

    def test_legacy_key_normalizes_bearer_prefix_and_wrapped_lines(self):
        key = "eyJhbGciOiJIUzI1NiJ9.payload.signature"
        headers = service_role_headers("  Bearer eyJhbGciOiJI\\nUzI1NiJ9.payload.\\nsignature  ")
        self.assertEqual(headers["apikey"], key)
        self.assertEqual(headers["Authorization"], "Bearer " + key)

    def test_opaque_secret_key_removes_wrapping_whitespace(self):
        headers = service_role_headers("sb_secret_example_\\nonly")
        self.assertEqual(headers["apikey"], "sb_secret_example_only")
        self.assertNotIn("Authorization", headers)


if __name__ == "__main__":
    unittest.main()
