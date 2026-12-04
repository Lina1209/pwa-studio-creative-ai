import unittest

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers
from app.services import generation_service, image_service, video_service, music_service, speech_service


class SupabaseHeaderContractTests(unittest.TestCase):
    def test_shared_helper_supports_both_key_formats(self):
        secret = "sb_secret_example_not_a_real_credential"
        headers = service_role_headers(secret, prefer=None)
        self.assertEqual(headers["apikey"], secret)
        self.assertNotIn("Authorization", headers)

        legacy = "eyJhbGci.eyJzdWI.abc123"
        headers = service_role_headers(legacy, prefer=None)
        self.assertEqual(headers["apikey"], legacy)
        self.assertEqual(headers["Authorization"], f"Bearer {legacy}")

    def test_every_generator_storage_adapter_uses_opaque_key_correctly(self):
        secret = "sb_secret_example_not_a_real_credential"
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key=secret)
        builders = [
            generation_service._headers,
            image_service._headers,
            video_service._headers,
            music_service._headers,
            speech_service._supabase_headers,
        ]
        for builder in builders:
            with self.subTest(builder=builder.__module__):
                headers = builder(settings)
                self.assertEqual(headers["apikey"], secret)
                self.assertNotIn("Authorization", headers)

    def test_every_generator_storage_adapter_preserves_legacy_jwt_support(self):
        legacy = "eyJhbGci.eyJzdWI.abc123"
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key=legacy)
        builders = [
            generation_service._headers,
            image_service._headers,
            video_service._headers,
            music_service._headers,
            speech_service._supabase_headers,
        ]
        for builder in builders:
            with self.subTest(builder=builder.__module__):
                headers = builder(settings)
                self.assertEqual(headers["apikey"], legacy)
                self.assertEqual(headers["Authorization"], f"Bearer {legacy}")


if __name__ == "__main__":
    unittest.main()
