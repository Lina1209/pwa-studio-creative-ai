import base64
import unittest
from unittest.mock import Mock

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.kling_video_provider import Kling4OmniProvider


class KlingProviderTests(unittest.TestCase):
    def test_disabled_by_default_and_never_calls_provider(self):
        provider = Kling4OmniProvider(Settings(kling_api_key="test-secret"))
        with self.assertRaises(HTTPException) as caught:
            provider.submit({"prompt": "A phoenix"}, idempotency_key="video-job-123")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertFalse(provider.capabilities()["provider_submission_enabled"])

    def test_builds_omni_payload_with_private_base64_reference(self):
        image = base64.b64encode(b"private-png-bytes").decode("ascii")
        provider = Kling4OmniProvider(Settings(kling_video_enabled=True, kling_api_key="test-secret"))
        payload = provider.build_payload({
            "prompt": "A phoenix flies through a storm.",
            "duration_seconds": 12,
            "resolution": "1080p",
            "aspect_ratio": "16:9",
            "reference_images": [{"base64": image, "mime_type": "image/png"}],
        }, idempotency_key="video-job-123")
        self.assertEqual(payload["contents"][0]["type"], "prompt")
        self.assertEqual(payload["contents"][1]["type"], "refer_image")
        self.assertEqual(payload["contents"][1]["url"], image)
        self.assertEqual(payload["contents"][1]["id"], "image_1")
        self.assertEqual(payload["settings"]["duration"], 12)
        self.assertEqual(payload["options"]["external_task_id"], "video-job-123")

    def test_rejects_url_instead_of_private_base64_reference(self):
        provider = Kling4OmniProvider(Settings(kling_video_enabled=True, kling_api_key="test-secret"))
        with self.assertRaises(HTTPException) as caught:
            provider.build_payload({
                "prompt": "A phoenix",
                "reference_images": [{"url": "https://example.test/ref.png", "mime_type": "image/png"}],
            }, idempotency_key="video-job-123")
        self.assertEqual(caught.exception.status_code, 422)

    def test_rejects_invalid_base64_and_unsupported_mime(self):
        provider = Kling4OmniProvider(Settings(kling_video_enabled=True, kling_api_key="test-secret"))
        for reference in (
            {"base64": "not base64!", "mime_type": "image/png"},
            {"base64": "YWJj", "mime_type": "image/webp"},
        ):
            with self.subTest(reference=reference), self.assertRaises(HTTPException):
                provider.build_payload({
                    "prompt": "A phoenix", "reference_images": [reference],
                }, idempotency_key="video-job-123")

    def test_rejects_invalid_duration_and_hdr_at_720p(self):
        provider = Kling4OmniProvider(Settings(kling_video_enabled=True, kling_api_key="test-secret"))
        for request in (
            {"prompt": "A phoenix", "duration_seconds": 31},
            {"prompt": "A phoenix", "resolution": "720p", "dynamic_range": "hdr"},
        ):
            with self.subTest(request=request):
                with self.assertRaises(HTTPException):
                    provider.build_payload(request, idempotency_key="video-job-123")

    def test_submit_normalizes_provider_receipt(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"code": 0, "data": {"id": "kling-task-1", "status": "submitted"}}
        client = Mock()
        client.request.return_value = response
        provider = Kling4OmniProvider(
            Settings(kling_video_enabled=True, kling_api_key="server-secret"),
            client=client,
        )
        result = provider.submit({"prompt": "A phoenix"}, idempotency_key="video-job-123")
        self.assertEqual(result, {
            "provider": "kling", "provider_job_id": "kling-task-1", "status": "submitted"
        })
        headers = client.request.call_args.kwargs["headers"]
        self.assertEqual(headers["Authorization"], "Bearer server-secret")

    def test_timeout_is_marked_uncertain_and_not_retried(self):
        client = Mock()
        client.request.side_effect = httpx.TimeoutException("timeout")
        provider = Kling4OmniProvider(
            Settings(kling_video_enabled=True, kling_api_key="server-secret"),
            client=client,
        )
        with self.assertRaises(HTTPException) as caught:
            provider.submit({"prompt": "A phoenix"}, idempotency_key="video-job-123")
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn("uncertain", caught.exception.detail.lower())
        self.assertEqual(client.request.call_count, 1)

    def test_status_queries_documented_task_id_endpoint(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {
            "code": 0,
            "data": [{
                "id": "kling-task-1",
                "status": "succeeded",
                "outputs": [{"type": "video", "url": "https://cdn.example.test/result.mp4", "duration": "12"}],
                "usage": {"output_duration": "12"},
            }],
        }
        client = Mock()
        client.request.return_value = response
        provider = Kling4OmniProvider(
            Settings(kling_video_enabled=True, kling_api_key="server-secret"),
            client=client,
        )
        result = provider.get_status("kling-task-1")
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["video_url"], "https://cdn.example.test/result.mp4")
        self.assertEqual(client.request.call_args.kwargs["params"], {"task_ids": "kling-task-1"})


    def test_reconciles_submission_by_external_task_id(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"code": 0, "data": [{
            "id": "kling-task-1",
            "external_id": "video-job-123",
            "status": "processing",
            "outputs": [],
        }]}
        client = Mock()
        client.request.return_value = response
        provider = Kling4OmniProvider(
            Settings(kling_video_enabled=True, kling_api_key="server-secret"),
            client=client,
        )
        result = provider.get_status_by_external_task_id("video-job-123")
        self.assertEqual(result["provider_job_id"], "kling-task-1")
        self.assertEqual(result["status"], "processing")
        self.assertEqual(client.request.call_args.kwargs["params"], {
            "external_task_ids": "video-job-123"
        })

    def test_external_task_id_not_found_returns_none(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"code": 0, "data": []}
        client = Mock()
        client.request.return_value = response
        provider = Kling4OmniProvider(
            Settings(kling_video_enabled=True, kling_api_key="server-secret"),
            client=client,
        )
        self.assertIsNone(provider.get_status_by_external_task_id("video-job-123"))

    def test_status_not_found_is_safe(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"code": 0, "data": []}
        client = Mock()
        client.request.return_value = response
        provider = Kling4OmniProvider(
            Settings(kling_video_enabled=True, kling_api_key="server-secret"),
            client=client,
        )
        with self.assertRaises(HTTPException) as caught:
            provider.get_status("kling-task-1")
        self.assertEqual(caught.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
