import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.video_service import estimate_video, create_video_generation, _actual_video_cost_usd


class _UploadResponse:
    def raise_for_status(self): pass


class _UploadClient:
    def __init__(self, *args, **kwargs): pass
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def post(self, url, **kwargs): return _UploadResponse()
    def delete(self, url, **kwargs): return _UploadResponse()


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

    @patch("app.services.video_service.httpx.Client", _UploadClient)
    @patch("app.services.video_service._signed_video_url", return_value="https://example.supabase.co/signed/video")
    @patch("app.services.video_service.extract_gemini_video", return_value=__import__(
        "app.services.video_provider", fromlist=["GeneratedVideo"]
    ).GeneratedVideo(b"video-bytes", "video/mp4"))
    @patch("app.services.video_service.get_gemini_video_operation")
    @patch("app.services.video_service._rest")
    def test_transient_actual_cost_write_failure_does_not_discard_completed_video(
        self, rest_mock, operation_mock, extract_mock, signed_url
    ):
        from uuid import UUID
        owner = "00000000-0000-0000-0000-000000000001"
        job_id = UUID("00000000-0000-0000-0000-000000000002")
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role")
        operation_mock.return_value = {
            "status": "completed",
            "usage": {
                "total_input_tokens": 26,
                "total_output_tokens": 28832,
                "total_thought_tokens": 453,
                "output_tokens_by_modality": [{"modality": "video", "tokens": 28832}],
            },
        }
        job = {
            "id": str(job_id), "status": "processing", "prompt": "A cinematic sunrise over a quiet sea.",
            "settings": {"interaction_id": "op-123", "duration_seconds": 5,
                         "aspect_ratio": "16:9", "model": "gemini-omni-1.2-flash"},
            "provider_job_id": "op-123", "estimated_cost_usd": 0.34754, "actual_cost_usd": None,
        }
        calls = []
        failed_once = {"value": False}
        def rest_call(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            body = kwargs.get("json_body", {})
            if method == "GET" and path == "generation_jobs":
                return [job]
            if method == "PATCH" and "actual_cost_usd" in body and "status" not in body and not failed_once["value"]:
                failed_once["value"] = True
                raise RuntimeError("temporary accounting write failure")
            if method == "POST" and path == "media_assets":
                return [{"id": "asset"}]
            return True
        rest_mock.side_effect = rest_call
        from app.services.video_service import check_video_generation
        result = check_video_generation(settings, owner, job_id)
        self.assertTrue(failed_once["value"])
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["estimated_cost_usd"], 0.34754)
        self.assertEqual(result["actual_cost_usd"], 0.3501)
        asset = next(k["json_body"] for m,p,k in calls if m == "POST" and p == "media_assets")
        self.assertEqual(asset["metadata"]["estimated_cost_usd"], 0.34754)
        self.assertEqual(asset["metadata"]["actual_cost_usd"], 0.3501)
        terminal = [k["json_body"] for m,p,k in calls
                    if m == "PATCH" and k["json_body"].get("status") == "succeeded"]
        self.assertTrue(terminal)
        self.assertEqual(terminal[-1]["actual_cost_usd"], 0.3501)
        signed_url.assert_called_once()

    @patch("app.services.video_service.extract_gemini_video", side_effect=ValueError("invalid media payload"))
    @patch("app.services.video_service.get_gemini_video_operation")
    @patch("app.services.video_service._rest")
    def test_completed_provider_usage_is_retained_when_video_extraction_fails(
        self, rest_mock, operation_mock, extract_mock
    ):
        from uuid import UUID
        owner = "00000000-0000-0000-0000-000000000001"
        job_id = UUID("00000000-0000-0000-0000-000000000002")
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role")
        operation_mock.return_value = {
            "status": "completed",
            "usage": {
                "total_input_tokens": 26,
                "total_output_tokens": 28832,
                "total_thought_tokens": 453,
                "output_tokens_by_modality": [{"modality": "video", "tokens": 28832}],
            },
        }
        job = {
            "id": str(job_id), "status": "processing", "prompt": "A cinematic sunrise over a quiet sea.",
            "settings": {"interaction_id": "op-123", "duration_seconds": 5,
                         "aspect_ratio": "16:9", "model": "gemini-omni-1.2-flash"},
            "provider_job_id": "op-123", "estimated_cost_usd": 0.34754,
        }
        calls = []
        def rest_call(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET" and path == "generation_jobs":
                return [job]
            return True
        rest_mock.side_effect = rest_call
        from app.services.video_service import check_video_generation
        with self.assertRaises(HTTPException):
            check_video_generation(settings, owner, job_id)
        failed = [k["json_body"] for m,p,k in calls
                  if m == "PATCH" and k["json_body"].get("status") == "failed"]
        self.assertTrue(failed)
        self.assertEqual(failed[-1]["actual_cost_usd"], 0.3501)
        extract_mock.assert_called_once()

    @patch("app.services.video_service._signed_video_url", return_value="https://example.supabase.co/signed/video")
    @patch("app.services.video_service._rest")
    def test_completed_video_poll_keeps_estimated_and_actual_cost_separate(self, rest_mock, signed_url):
        from uuid import UUID
        owner = "00000000-0000-0000-0000-000000000001"
        job_id = UUID("00000000-0000-0000-0000-000000000002")
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role")
        rest_mock.return_value = [{
            "id": str(job_id), "status": "succeeded",
            "settings": {"object_path": f"{owner}/videos/result.mp4"},
            "estimated_cost_usd": 0.34754, "actual_cost_usd": 0.3501,
        }]
        from app.services.video_service import check_video_generation
        result = check_video_generation(settings, owner, job_id)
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


    @patch("app.services.video_service.start_gemini_video")
    @patch("app.services.video_service.create_generation_job", return_value={"id": "job-unknown", "settings": {}})
    @patch("app.services.video_service._rest")
    def test_ambiguous_provider_submit_keeps_job_processing_and_never_marks_failed(
        self, rest, create_job, start_video
    ):
        from app.services.video_provider import VideoSubmissionUncertainError
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        prompt = "A cinematic sunrise over a quiet sea."
        quote = estimate_video(settings, prompt, "16:9", 5)
        calls = []

        def rest_call(_settings, method, path, **kwargs):
            body = kwargs.get("json_body") or {}
            calls.append((method, path, kwargs))
            if path.endswith("claim_generation_quote"):
                return {"allowed": True, "claim_id": "claim-unknown"}
            if path.endswith("reserve_generation_quota"):
                return {"allowed": True, "reservation_id": "reservation-unknown"}
            if path.endswith("attach_generation_quote_claim"):
                return True
            if path.endswith("attach_generation_quota_reservation") or path.endswith("release_generation_quota"):
                return True
            return True

        rest.side_effect = rest_call
        start_video.side_effect = VideoSubmissionUncertainError("response timeout")
        result = create_video_generation(
            settings, "00000000-0000-0000-0000-000000000001",
            prompt=prompt, aspect_ratio="16:9", duration_seconds=5, quote_id=quote["quote_id"],
        )
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        patches = [k["json_body"] for m, p, k in calls if m == "PATCH" and p == "generation_jobs"]
        self.assertTrue(any(x.get("settings", {}).get("submission_state") == "unknown" for x in patches))
        self.assertNotIn("failed", [x.get("status") for x in patches])

    @patch("app.services.video_service._rest")
    def test_poll_of_unknown_submission_returns_reconciliation_state(self, rest):
        from uuid import UUID
        owner = "00000000-0000-0000-0000-000000000001"
        job_id = UUID("00000000-0000-0000-0000-000000000002")
        settings = Settings(supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role")
        rest.return_value = [{
            "id": str(job_id), "status": "processing",
            "settings": {"submission_state": "unknown", "reconciliation_required": True},
            "provider_job_id": None, "estimated_cost_usd": 0.34754,
            "actual_cost_usd": None, "error_message": "unknown outcome",
        }]
        from app.services.video_service import check_video_generation
        result = check_video_generation(settings, owner, job_id)
        self.assertEqual(result["status"], "processing")
        self.assertTrue(result["reconciliation_required"])
        self.assertIn("не запускайте", result["message"].lower())



if __name__ == "__main__":
    unittest.main()
