import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.music_service import estimate_music, generate_and_store_music


class MusicQuoteTests(unittest.TestCase):
    def test_full_song_and_clip_prices(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        full = estimate_music(settings, "A cinematic orchestral theme for a fantasy film.", "lyria-3.5")
        clip = estimate_music(settings, "A short ambient loop for a quiet scene.", "lyria-3-clip-preview")
        self.assertEqual(full["estimated_cost_usd"], 0.08)
        self.assertEqual(clip["estimated_cost_usd"], 0.04)
        self.assertTrue(full["can_generate"])

    def test_generation_stays_disabled_until_paid_tier_is_verified(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="unverified")
        quote = estimate_music(settings, "A cinematic orchestral theme for a fantasy film.", "lyria-3.5")
        self.assertFalse(quote["can_generate"])

    def test_quote_id_changes_when_prompt_changes(self):
        settings = Settings()
        first = estimate_music(settings, "A cinematic orchestral theme for a fantasy film.", "lyria-3.5")
        second = estimate_music(settings, "A calm acoustic guitar theme for a quiet morning.", "lyria-3.5")
        self.assertNotEqual(first["quote_id"], second["quote_id"])

    @patch("app.services.music_service._rest", return_value=[{"id": "already-used"}])
    @patch("app.services.music_service.create_generation_job")
    def test_replayed_quote_is_rejected_before_provider_call(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_music(settings, "A cinematic orchestral theme for a fantasy film.", "lyria-3.5")
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_music(settings, "00000000-0000-0000-0000-000000000001",
                                     prompt="A cinematic orchestral theme for a fantasy film.",
                                     model="lyria-3.5", quote_id=quote["quote_id"])
        self.assertEqual(raised.exception.status_code, 409)
        create_job.assert_not_called()

    @patch("app.services.music_service._rest")
    @patch("app.services.music_service.create_generation_job")
    def test_daily_limit_blocks_fourth_music_request(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_music(settings, "A cinematic orchestral theme for a fantasy film.", "lyria-3.5")
        def rest_call(_settings, method, path, **kwargs):
            if path.endswith("claim_generation_quote"):
                return {"allowed": True, "claim_id": "claim-limit"}
            if path.endswith("reserve_generation_quota"):
                return {"allowed": False, "reservation_id": None}
            return True
        rest.side_effect = rest_call
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_music(settings, "00000000-0000-0000-0000-000000000001",
                                     prompt="A cinematic orchestral theme for a fantasy film.",
                                     model="lyria-3.5", quote_id=quote["quote_id"])
        self.assertEqual(raised.exception.status_code, 429)
        create_job.assert_not_called()
        self.assertTrue(any(call.args[2].endswith("release_generation_quote_claim") for call in rest.call_args_list))


    @patch("app.services.music_service.generate_lyria_music")
    @patch("app.services.music_service.create_generation_job", return_value={"id": "music-unknown", "settings": {}})
    @patch("app.services.music_service._rest")
    def test_ambiguous_lyria_submit_is_held_and_not_marked_failed(
        self, rest, create_job, generate_music
    ):
        from app.services.music_provider import MusicSubmissionUncertainError
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        prompt = "A cinematic orchestral theme for a fantasy film."
        quote = estimate_music(settings, prompt, "lyria-3.5")
        calls = []

        def rest_call(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if path.endswith("claim_generation_quote"):
                return {"allowed": True, "claim_id": "claim-music"}
            if path.endswith("reserve_generation_quota"):
                return {"allowed": True, "reservation_id": "reservation-music"}
            if path.endswith("attach_generation_quote_claim"):
                return True
            if path.endswith("attach_generation_quota_reservation") or path.endswith("release_generation_quota"):
                return True
            return True

        rest.side_effect = rest_call
        generate_music.side_effect = MusicSubmissionUncertainError("timeout")
        result = generate_and_store_music(
            settings, "00000000-0000-0000-0000-000000000001",
            prompt=prompt, model="lyria-3.5", quote_id=quote["quote_id"],
        )
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        patches = [k["json_body"] for m, p, k in calls if m == "PATCH" and p == "generation_jobs"]
        self.assertTrue(any(x.get("settings", {}).get("submission_state") == "unknown" for x in patches))
        self.assertNotIn("failed", [x.get("status") for x in patches])


if __name__ == "__main__":
    unittest.main()
