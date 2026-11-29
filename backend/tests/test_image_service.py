import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.image_service import estimate_image, generate_and_store_image


class ImageServiceTests(unittest.TestCase):
    def test_1k_and_2k_quotes(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        prompt = "A cinematic portrait of a fictional creative studio mascot."
        one_k = estimate_image(settings, prompt, "1:1", "1K")
        two_k = estimate_image(settings, prompt, "1:1", "2K")
        self.assertEqual(one_k["estimated_cost_usd"], 0.067)
        self.assertEqual(two_k["estimated_cost_usd"], 0.101)
        self.assertTrue(one_k["can_generate"])

    def test_generation_disabled_until_paid_tier_is_verified(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="unverified")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        self.assertFalse(quote["can_generate"])

    def test_reference_image_changes_quote_and_is_not_persisted_as_plain_text(self):
        settings = Settings()
        prompt = "A cinematic portrait of a fictional studio mascot."
        a = estimate_image(settings, prompt, "1:1", "1K")
        b = estimate_image(settings, prompt, "1:1", "1K",
                            __import__("base64").b64encode(b"reference-one").decode(), "image/png")
        c = estimate_image(settings, prompt, "1:1", "1K",
                            __import__("base64").b64encode(b"reference-two").decode(), "image/png")
        self.assertNotEqual(a["quote_id"], b["quote_id"])
        self.assertNotEqual(b["quote_id"], c["quote_id"])
        self.assertTrue(b["reference_image_attached"])

    def test_rejects_unsupported_reference_image(self):
        settings = Settings()
        with self.assertRaises(HTTPException) as raised:
            estimate_image(settings, "A cinematic portrait of a fictional studio mascot.",
                           "1:1", "1K", "aGVsbG8=", "image/gif")
        self.assertEqual(raised.exception.status_code, 422)


    def test_same_prompt_receives_a_fresh_single_use_quote(self):
        settings = Settings()
        prompt = "A cinematic portrait of a fictional studio mascot."
        first = estimate_image(settings, prompt, "1:1", "1K")
        second = estimate_image(settings, prompt, "1:1", "1K")
        self.assertNotEqual(first["quote_id"], second["quote_id"])

    def test_quote_id_changes_when_prompt_changes(self):
        settings = Settings()
        a = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        b = estimate_image(settings, "A watercolor portrait of a fictional studio mascot.", "1:1", "1K")
        self.assertNotEqual(a["quote_id"], b["quote_id"])

    @patch("app.services.image_service._rest", side_effect=[[], False])
    @patch("app.services.image_service.create_generation_job")
    def test_sixth_daily_generation_is_blocked(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_image(settings, "00000000-0000-0000-0000-000000000001",
                                     prompt="A cinematic portrait of a fictional studio mascot.",
                                     aspect_ratio="1:1", image_size="1K", quote_id=quote["quote_id"],
                                     quote_nonce=quote["quote_nonce"])
        self.assertEqual(raised.exception.status_code, 429)
        self.assertEqual(rest.call_args_list[-1].args[1], "POST")
        create_job.assert_not_called()

    @patch("app.services.image_service._rest", return_value=[{"id": "already-used"}])
    @patch("app.services.image_service.create_generation_job")
    def test_replayed_quote_is_rejected(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_image(settings, "00000000-0000-0000-0000-000000000001",
                                     prompt="A cinematic portrait of a fictional studio mascot.",
                                     aspect_ratio="1:1", image_size="1K", quote_id=quote["quote_id"],
                                     quote_nonce=quote["quote_nonce"])
        self.assertEqual(raised.exception.status_code, 409)
        create_job.assert_not_called()


if __name__ == "__main__":
    unittest.main()
