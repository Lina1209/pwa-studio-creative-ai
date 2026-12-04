import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.video_service import estimate_video, create_video_generation


class VideoServiceTests(unittest.TestCase):
    def test_video_quotes_scale_by_duration(self):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        prompt = "A cinematic sunrise over a quiet sea with gentle camera movement."
        five = estimate_video(settings, prompt, "16:9", 5)
        ten = estimate_video(settings, prompt, "16:9", 10)
        self.assertEqual(five["estimated_cost_usd"], 0.5068)
        self.assertEqual(ten["estimated_cost_usd"], 1.0136)
        self.assertTrue(five["can_generate"])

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

    @patch("app.services.video_service._rest", side_effect=[[], [{"id": "1"}, {"id": "2"}]])
    @patch("app.services.video_service.create_generation_job")
    def test_third_daily_video_is_blocked(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_video(settings, "A cinematic sunrise over a quiet sea.", "16:9", 5)
        with self.assertRaises(HTTPException) as raised:
            create_video_generation(settings, "00000000-0000-0000-0000-000000000001",
                                    prompt="A cinematic sunrise over a quiet sea.",
                                    aspect_ratio="16:9", duration_seconds=5, quote_id=quote["quote_id"])
        self.assertEqual(raised.exception.status_code, 429)
        create_job.assert_not_called()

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


    @patch("app.services.video_service.start_gemini_video", side_effect=__import__("app.services.video_provider", fromlist=["VideoProviderError"]).VideoProviderError("connection lost"))
    @patch("app.services.video_service.create_generation_job", return_value={"id": "job-uncertain", "settings": {}})
    @patch("app.services.video_service._rest")
    def test_ambiguous_provider_submission_remains_processing(self, rest, create_job, start_video):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        def rest_call(settings_arg, method, path, **kwargs):
            if path == "generation_jobs" and method == "GET":
                return []
            if path == "rpc/reserve_generation_quota":
                return {"allowed": True, "reservation_id": "reservation-1"}
            return True
        rest.side_effect = rest_call
        quote = estimate_video(settings, "A cinematic sunrise over a quiet sea.", "16:9", 5)
        result = create_video_generation(settings, "00000000-0000-0000-0000-000000000001",
            prompt="A cinematic sunrise over a quiet sea.", aspect_ratio="16:9",
            duration_seconds=5, quote_id=quote["quote_id"])
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        updates = [call.kwargs.get("json_body", {}) for call in rest.call_args_list]
        self.assertTrue(any(x.get("error_code") == "video_submission_unknown" for x in updates))
        self.assertFalse(any(x.get("status") == "failed" for x in updates))
        create_job.assert_called_once()
        start_video.assert_called_once()

    @patch("app.services.video_service._rest", return_value=[{
        "id": "job-uncertain", "status": "processing", "settings": {},
        "provider_job_id": None, "estimated_cost_usd": 0.5,
    }])
    def test_missing_provider_id_is_reconciliation_not_retryable_failure(self, rest):
        settings = Settings()
        from uuid import UUID
        result = __import__("app.services.video_service", fromlist=["check_video_generation"]).check_video_generation(
            settings, "00000000-0000-0000-0000-000000000001",
            UUID("00000000-0000-0000-0000-000000000002"))
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        self.assertIn("не запускайте повторно", result["message"])


    @patch("app.services.video_service.get_gemini_video_operation", return_value={"status": "provider_new_state"})
    @patch("app.services.video_service._rest", return_value=[{
        "id": "job-unknown", "status": "processing", "settings": {},
        "provider_job_id": "gemini-interaction-1", "estimated_cost_usd": 0.5,
    }])
    def test_unknown_provider_status_is_not_marked_failed(self, rest, get_operation):
        settings = Settings()
        from uuid import UUID
        result = __import__("app.services.video_service", fromlist=["check_video_generation"]).check_video_generation(
            settings, "00000000-0000-0000-0000-000000000001",
            UUID("00000000-0000-0000-0000-000000000003"))
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        rest.assert_called_once()
        get_operation.assert_called_once()


    @patch("app.services.video_service.extract_gemini_video")
    @patch("app.services.video_service.get_gemini_video_operation", return_value={
        "status": "completed", "steps": [], "usage": {}
    })
    @patch("app.services.video_service.httpx.Client")
    @patch("app.services.video_service._rest")
    def test_completed_provider_job_remains_recoverable_after_media_metadata_failure(
        self, rest, http_client, get_operation, extract_video
    ):
        from uuid import UUID
        from app.services.video_provider import GeneratedVideo

        settings = Settings(
            gemini_api_key="test",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-role",
        )
        rest.side_effect = [
            [{
                "id": "job-storage-retry", "status": "processing",
                "settings": {"interaction_id": "gemini-interaction-1", "duration_seconds": 5},
                "provider_job_id": "gemini-interaction-1",
                "estimated_cost_usd": 0.5, "actual_cost_usd": None,
                "prompt": "A cinematic sunrise over a quiet sea.",
            }],
            None,  # media_assets insert fails after upload
            None,  # storage failure state is recorded as retryable
        ]
        extract_video.return_value = GeneratedVideo(content=b"mp4-data", mime_type="video/mp4")
        client = http_client.return_value.__enter__.return_value
        client.post.return_value.raise_for_status.return_value = None
        result = __import__("app.services.video_service", fromlist=["check_video_generation"]).check_video_generation(
            settings, "00000000-0000-0000-0000-000000000001",
            UUID("00000000-0000-0000-0000-000000000004"),
        )
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        self.assertIn("не запускайте новую генерацию", result["message"])
        self.assertTrue(any(
            call.kwargs.get("json_body", {}).get("error_code") == "video_storage_retryable"
            for call in rest.call_args_list
        ))
        get_operation.assert_called_once_with(settings, "gemini-interaction-1")


    def test_supabase_headers_support_opaque_secret_key(self):
        from app.services.video_service import _headers
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key="sb_secret_test_key")
        headers = _headers(settings, "video/mp4")
        self.assertEqual(headers["apikey"], "sb_secret_test_key")
        self.assertNotIn("Authorization", headers)
        self.assertEqual(headers["Content-Type"], "video/mp4")

    def test_supabase_headers_keep_bearer_for_legacy_jwt_key(self):
        from app.services.video_service import _headers
        key = "eyJhbGciOiJIUzI1NiJ9.payload.signature"
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key=key)
        headers = _headers(settings)
        self.assertEqual(headers["apikey"], key)
        self.assertEqual(headers["Authorization"], f"Bearer {key}")



if __name__ == "__main__":
    unittest.main()
