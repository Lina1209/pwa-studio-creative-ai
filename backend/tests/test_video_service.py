import unittest
from uuid import UUID
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.video_service import estimate_video, create_video_generation, check_video_generation, _actual_video_cost_usd


class VideoServiceTests(unittest.TestCase):
    def test_video_quotes_scale_by_duration(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        prompt = "A cinematic sunrise over a quiet sea with gentle camera movement."
        five = estimate_video(settings, prompt, "16:9", 5)
        ten = estimate_video(settings, prompt, "16:9", 10)
        self.assertEqual(five["estimated_cost_usd"], 0.34754)
        self.assertEqual(ten["estimated_cost_usd"], 0.69506)
        self.assertTrue(five["can_generate"])
        self.assertEqual(five["model"], "gemini-omni-1.2-flash")
        self.assertEqual(five["price_per_second_usd"], 0.069504)

    def test_actual_video_cost_includes_all_billable_omni_1_2_usage(self):
        # Input: 100 prompt + 10 tool-use tokens at $1.50/M.
        # Output: 5,792 video tokens at $12/M, 208 text + 50 thought tokens at $9/M.
        usage = {
            "total_input_tokens": 100,
            "total_tool_use_tokens": 10,
            "total_output_tokens": 6000,
            "total_thought_tokens": 50,
            "output_tokens_by_modality": [
                {"modality": "video", "tokens": 5792},
                {"modality": "text", "tokens": 208},
            ],
        }
        self.assertEqual(_actual_video_cost_usd(usage), 0.071991)

    def test_actual_video_cost_accepts_documented_usage_without_tool_use_field(self):
        usage = {
            "total_input_tokens": 26,
            "total_output_tokens": 28832,
            "total_thought_tokens": 453,
            "output_tokens_by_modality": [{"modality": "video", "tokens": 28832}],
        }
        self.assertEqual(_actual_video_cost_usd(usage), 0.3501)

    def test_actual_video_cost_stays_unset_without_complete_provider_usage(self):
        self.assertIsNone(_actual_video_cost_usd(None))
        self.assertIsNone(_actual_video_cost_usd({"output_tokens_by_modality": []}))
        self.assertIsNone(_actual_video_cost_usd({
            "total_input_tokens": 100,
            "total_tool_use_tokens": 0,
            "total_output_tokens": 5792,
            "total_thought_tokens": 0,
            "output_tokens_by_modality": [{"modality": "video", "tokens": 5792}],
        } | {"total_thought_tokens": -1}))
        self.assertIsNone(_actual_video_cost_usd({
            "total_input_tokens": 100,
            "total_tool_use_tokens": 0,
            "total_output_tokens": 5792,
            "total_thought_tokens": 0,
            "output_tokens_by_modality": [{"modality": "video", "tokens": "unknown"}],
        }))

    @patch("app.services.video_service._signed_video_url", return_value="https://example.supabase.co/signed/video")
    @patch("app.services.video_service._rest")
    def test_completed_video_status_keeps_estimated_and_actual_cost_separate(self, rest_mock, signed_url):
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role")
        rest_mock.return_value = [{
            "id": "00000000-0000-0000-0000-000000000002",
            "status": "succeeded",
            "settings": {"object_path": "00000000-0000-0000-0000-000000000001/videos/result.mp4"},
            "estimated_cost_usd": 0.34754,
            "actual_cost_usd": 0.3501,
        }]
        result = check_video_generation(
            settings, "00000000-0000-0000-0000-000000000001",
            UUID("00000000-0000-0000-0000-000000000002"),
        )
        self.assertEqual(result["estimated_cost_usd"], 0.34754)
        self.assertEqual(result["actual_cost_usd"], 0.3501)
        signed_url.assert_called_once()

    def test_video_generation_requires_paid_tier(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="unverified")
        quote = estimate_video(settings, "A cinematic sunrise over a quiet sea.", "16:9", 5)
        self.assertFalse(quote["can_generate"])

    def test_reference_image_changes_video_quote(self):
        import base64
        settings = Settings()
        prompt = "A cinematic sunrise over a quiet sea."
        a = estimate_video(settings, prompt, "16:9", 5)
        b = estimate_video(settings, prompt, "16:9", 5, base64.b64encode(b"frame-a").decode(), "image/png")
        c = estimate_video(settings, prompt, "16:9", 5, base64.b64encode(b"frame-b").decode(), "image/png")
        self.assertNotEqual(a["quote_id"], b["quote_id"])
        self.assertNotEqual(b["quote_id"], c["quote_id"])
        self.assertTrue(b["reference_image_attached"])

    def test_quote_changes_with_duration(self):
        settings = Settings()
        prompt = "A cinematic sunrise over a quiet sea."
        five = estimate_video(settings, prompt, "16:9", 5)
        eight = estimate_video(settings, prompt, "16:9", 8)
        self.assertNotEqual(five["quote_id"], eight["quote_id"])

    @patch("app.services.video_service._rest")
    @patch("app.services.video_service.create_generation_job")
    def test_third_daily_video_is_blocked(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_video(settings, "A cinematic sunrise over a quiet sea.", "16:9", 5)
        def rest_call(_settings, method, path, **kwargs):
            if path.endswith("claim_generation_quote"):
                return {"allowed": True, "claim_id": "claim-limit"}
            if path.endswith("reserve_generation_quota"):
                return {"allowed": False, "reservation_id": None}
            return True
        rest.side_effect = rest_call
        with self.assertRaises(HTTPException) as raised:
            create_video_generation(settings, "00000000-0000-0000-0000-000000000001",
                                    prompt="A cinematic sunrise over a quiet sea.",
                                    aspect_ratio="16:9", duration_seconds=5, quote_id=quote["quote_id"])
        self.assertEqual(raised.exception.status_code, 429)
        create_job.assert_not_called()
        self.assertTrue(any(call.args[2].endswith("release_generation_quote_claim") for call in rest.call_args_list))

    @patch("app.services.video_service._rest", return_value=[{"id": "used"}])
    @patch("app.services.video_service.create_generation_job")
    def test_quote_replay_is_rejected(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_video(settings, "A cinematic sunrise over a quiet sea.", "16:9", 5)
        with self.assertRaises(HTTPException) as raised:
            create_video_generation(settings, "00000000-0000-0000-0000-000000000001",
                                    prompt="A cinematic sunrise over a quiet sea.",
                                    aspect_ratio="16:9", duration_seconds=5, quote_id=quote["quote_id"])
        self.assertEqual(raised.exception.status_code, 409)
        create_job.assert_not_called()

    @patch("app.services.video_service.start_gemini_video")
    @patch("app.services.video_service.create_generation_job", return_value={"id": "job-recovery", "settings": {}})
    @patch("app.services.video_service._rest")
    def test_provider_accepted_job_is_not_marked_failed_when_id_persistence_retries(
        self, rest, create_job, start_video
    ):
        from types import SimpleNamespace
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        prompt = "A cinematic sunrise over a quiet sea."
        quote = estimate_video(settings, prompt, "16:9", 5)
        start_video.return_value = SimpleNamespace(interaction_id="gemini-op-123")
        persistence_attempts = []

        def rest_call(_settings, method, path, **kwargs):
            body = kwargs.get("json_body") or {}
            if path.endswith("claim_generation_quote"):
                return {"allowed": True, "claim_id": "claim-123"}
            if path.endswith("reserve_generation_quota"):
                return {"allowed": True, "reservation_id": "reservation-123"}
            if path.endswith("attach_generation_quote_claim"):
                return True
            if path.endswith("attach_generation_quota_reservation") or path.endswith("release_generation_quota"):
                return True
            if method == "PATCH" and body.get("status") == "processing" and "provider_job_id" not in body:
                return True
            if method == "PATCH" and body.get("provider_job_id") == "gemini-op-123":
                persistence_attempts.append(body)
                if len(persistence_attempts) == 1:
                    raise HTTPException(status_code=502, detail="temporary persistence error")
                return True
            raise AssertionError(f"Unexpected REST call: {method} {path} {body}")

        rest.side_effect = rest_call
        result = create_video_generation(
            settings, "00000000-0000-0000-0000-000000000001",
            prompt=prompt, aspect_ratio="16:9", duration_seconds=5, quote_id=quote["quote_id"],
        )
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["recovery_pending"])
        self.assertEqual(len(persistence_attempts), 2)
        self.assertEqual(persistence_attempts[1]["provider_job_id"], "gemini-op-123")
        self.assertNotIn("failed", [call.kwargs.get("json_body", {}).get("status") for call in rest.call_args_list])


if __name__ == "__main__":
    unittest.main()
