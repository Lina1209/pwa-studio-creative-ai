import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.image_service import estimate_image, generate_and_store_image, _actual_image_cost_usd
from app.services.image_provider import GeneratedImage


class _StorageResponse:
    status_code = 200
    content = b"ok"
    def __init__(self, payload=None):
        self.payload = payload or {"signedURL": "/object/sign/studio-media/image?token=test"}
    def raise_for_status(self): pass
    def json(self): return self.payload


class _StorageClient:
    def __init__(self, *args, **kwargs): pass
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def post(self, url, **kwargs):
        if "/sign/" in url:
            return _StorageResponse()
        return _StorageResponse({"Key": "uploaded"})
    def delete(self, url, **kwargs): return _StorageResponse()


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

    def test_actual_image_cost_uses_complete_provider_usage(self):
        usage_1k = {
            "promptTokenCount": 100,
            "candidatesTokenCount": 1120,
            "thoughtsTokenCount": 20,
            "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": 1120}],
        }
        usage_2k = {
            "promptTokenCount": 100,
            "candidatesTokenCount": 1680,
            "thoughtsTokenCount": 20,
            "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": 1680}],
        }
        self.assertEqual(_actual_image_cost_usd(usage_1k, "1K", "gemini-3.1-flash-image"), 0.06731)
        self.assertEqual(_actual_image_cost_usd(usage_2k, "2K", "gemini-3.1-flash-image"), 0.10091)

    def test_actual_image_cost_stays_unset_for_incomplete_usage(self):
        self.assertIsNone(_actual_image_cost_usd(None, "1K", "gemini-3.1-flash-image"))
        self.assertIsNone(_actual_image_cost_usd({
            "promptTokenCount": 100,
            "candidatesTokenCount": 1120,
            "thoughtsTokenCount": 0,
            "candidatesTokensDetails": [],
        }, "1K", "gemini-3.1-flash-image"))
        self.assertIsNone(_actual_image_cost_usd({
            "promptTokenCount": 100,
            "candidatesTokenCount": 1120,
            "thoughtsTokenCount": 0,
            "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": 1680}],
        }, "1K", "gemini-3.1-flash-image"))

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

    def test_quote_id_changes_when_prompt_changes(self):
        settings = Settings()
        a = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        b = estimate_image(settings, "A watercolor portrait of a fictional studio mascot.", "1:1", "1K")
        self.assertNotEqual(a["quote_id"], b["quote_id"])

    @patch("app.services.image_service.httpx.Client", _StorageClient)
    @patch("app.services.image_service.create_job_with_quota", return_value={"id": "00000000-0000-0000-0000-000000000002"})
    @patch("app.services.image_service.generate_gemini_image")
    @patch("app.services.image_service._rest")
    def test_temporary_actual_cost_write_failure_does_not_discard_generated_image(self, rest_mock, provider, quota):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        prompt = "A cinematic portrait of a fictional creative studio mascot."
        quote = estimate_image(settings, prompt, "1:1", "1K")
        usage = {
            "promptTokenCount": 100,
            "candidatesTokenCount": 1120,
            "thoughtsTokenCount": 0,
            "candidatesTokensDetails": [{"modality": "IMAGE", "tokenCount": 1120}],
        }
        provider.return_value = GeneratedImage(b"PNGDATA", "image/png", "gemini-3.1-flash-image", usage)
        calls = []
        failed_once = {"value": False}
        def rest_call(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            body = kwargs.get("json_body", {})
            if method == "PATCH" and "actual_cost_usd" in body and not failed_once["value"]:
                failed_once["value"] = True
                raise RuntimeError("temporary accounting write failure")
            if method == "POST" and path == "media_assets":
                return [{"id": "asset"}]
            return True
        rest_mock.side_effect = rest_call
        result = generate_and_store_image(settings, "00000000-0000-0000-0000-000000000001",
                                          prompt=prompt, aspect_ratio="1:1", image_size="1K",
                                          quote_id=quote["quote_id"])
        self.assertTrue(failed_once["value"])
        self.assertEqual(result["actual_cost_usd"], 0.06725)
        terminal = [k["json_body"] for m,p,k in calls
                    if m == "PATCH" and k["json_body"].get("status") == "succeeded"]
        self.assertTrue(terminal)
        self.assertEqual(terminal[-1]["actual_cost_usd"], 0.06725)

    @patch("app.services.image_service._rest")
    @patch("app.services.image_service.create_generation_job")
    def test_sixth_daily_generation_is_blocked(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        def rest_call(_settings, method, path, **kwargs):
            if path.endswith("claim_generation_quote"):
                return {"allowed": True, "claim_id": "claim-limit"}
            if path.endswith("reserve_generation_quota"):
                return {"allowed": False, "reservation_id": None}
            return True
        rest.side_effect = rest_call
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_image(settings, "00000000-0000-0000-0000-000000000001",
                                     prompt="A cinematic portrait of a fictional studio mascot.",
                                     aspect_ratio="1:1", image_size="1K", quote_id=quote["quote_id"])
        self.assertEqual(raised.exception.status_code, 429)
        create_job.assert_not_called()
        self.assertTrue(any(call.args[2].endswith("release_generation_quote_claim") for call in rest.call_args_list))

    @patch("app.services.image_service._rest", return_value=[{"id": "already-used"}])
    @patch("app.services.image_service.create_generation_job")
    def test_replayed_quote_is_rejected(self, create_job, rest):
        settings = Settings(gemini_api_key="test", supabase_url="https://example.supabase.co",
                            supabase_service_role_key="test-role", gemini_api_tier="paid")
        quote = estimate_image(settings, "A cinematic portrait of a fictional studio mascot.", "1:1", "1K")
        with self.assertRaises(HTTPException) as raised:
            generate_and_store_image(settings, "00000000-0000-0000-0000-000000000001",
                                     prompt="A cinematic portrait of a fictional studio mascot.",
                                     aspect_ratio="1:1", image_size="1K", quote_id=quote["quote_id"])
        self.assertEqual(raised.exception.status_code, 409)
        create_job.assert_not_called()


if __name__ == "__main__":
    unittest.main()
