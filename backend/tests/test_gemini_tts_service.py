import unittest
from decimal import Decimal
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services import gemini_tts_service as service


class GeminiTTSServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            gemini_tts_service_account_json='{"type":"service_account"}',
            gemini_tts_project_id="test-project",
            gemini_tts_location="global",
            gemini_tts_enabled=True,
            gemini_tts_paid_requests_enabled=True,
            gemini_tts_input_rate_usd_per_million="1.0",
            gemini_tts_audio_rate_usd_per_million="12.0",
            gemini_tts_price_version="gemini-tts-2027-v1",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test",
        )

    def test_unconfigured_price_fails_closed(self):
        settings = Settings(
            gemini_tts_service_account_json=None, gemini_tts_project_id=None,
            gemini_tts_enabled=True, gemini_tts_paid_requests_enabled=True,
        )
        with self.assertRaises(HTTPException) as exc:
            service._configured_price(settings)
        self.assertEqual(exc.exception.status_code, 503)

    def test_disabled_feature_fails_closed(self):
        settings = Settings(gemini_api_key="server-secret", gemini_api_tier="paid")
        with self.assertRaises(HTTPException):
            service._configured_price(settings)

    def test_estimate_adds_margin_and_bounds_duration(self):
        cost, input_tokens, audio_tokens = service._estimate(
            "Привет мир", Decimal("1"), Decimal("12")
        )
        self.assertGreater(cost, Decimal("0"))
        self.assertGreaterEqual(input_tokens, 1)
        self.assertEqual(audio_tokens, 125)

    @patch("app.services.gemini_tts_service.ensure_project_owned", return_value=None)
    @patch("app.services.gemini_tts_service._rest")
    @patch("app.services.gemini_tts_service.get_credit_balance", return_value={"available_credits": 999, "reserved_credits": 0})
    def test_quote_persists_fingerprint_and_expiry(self, balance, rest, project):
        result = service.estimate_speech(
            self.settings, "00000000-0000-0000-0000-000000000001",
            text="Привет мир", voice="Kore",
        )
        self.assertTrue(result["quote_id"])
        self.assertEqual(rest.call_args.args[1], "POST")
        self.assertEqual(rest.call_args.args[2], "speech_generation_quotes")
        self.assertEqual(len(rest.call_args.kwargs["body"]["request_fingerprint"]), 64)

    @patch("app.services.gemini_tts_service.ensure_project_owned", return_value=None)
    @patch("app.services.gemini_tts_service._rest")
    def test_admission_rejects_replay_and_does_not_return_job(self, rest, project):
        rest.return_value = [{"outcome": "already_admitted", "job_id": "job", "financial_link_id": "link"}]
        with self.assertRaises(HTTPException) as exc:
            service.admit_speech(
                self.settings, "00000000-0000-0000-0000-000000000001",
                quote_id="00000000-0000-0000-0000-000000000002",
                text="Привет мир",
            )
        self.assertEqual(exc.exception.status_code, 409)


    @patch("app.services.gemini_tts_service.admit_speech", return_value={
        "job_id": "00000000-0000-0000-0000-000000000010",
        "owner_credit_exempt": True, "estimated_cost_usd": "0.000100",
        "estimated_credits": 0, "price_version": "test-v1"})
    @patch("app.services.gemini_tts_provider.generate_speech")
    @patch("app.services.media_upload_service.upload_media", return_value={
        "id": "00000000-0000-0000-0000-000000000020",
        "file_name": "speech.wav", "file_type": "audio/wav", "metadata": {}})
    @patch("app.services.gemini_tts_service._rest")
    @patch("app.services.creative_job_financial_service.finish_creative_job_financials")
    def test_generation_persists_audio_and_settles_estimated_cost(
        self, finish, rest, upload, generate, admission
    ):
        rest.side_effect = lambda settings, method, path, **kwargs: [
            {"id": ("00000000-0000-0000-0000-000000000010"
                    if path == "generation_jobs" else "00000000-0000-0000-0000-000000000020")}
        ]
        generate.return_value = {
            "audio_bytes": b"wav", "audio": {"duration_seconds": 2.0, "sample_rate_hertz": 24000}}
        result = service.generate_and_store_speech(
            self.settings, "00000000-0000-0000-0000-000000000001",
            quote_id="00000000-0000-0000-0000-000000000002", text="Привет мир")
        self.assertEqual(result["asset_id"], "00000000-0000-0000-0000-000000000020")
        self.assertEqual(upload.call_args.kwargs["idempotency_key"],
                         "gen-speech:00000000-0000-0000-0000-000000000010")
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(finish.call_args.kwargs["status"], "settled")

    @patch("app.services.gemini_tts_service.admit_speech", return_value={
        "job_id": "00000000-0000-0000-0000-000000000010",
        "owner_credit_exempt": False, "estimated_cost_usd": "0.000100",
        "estimated_credits": 1, "price_version": "test-v1"})
    @patch("app.services.gemini_tts_provider.generate_speech")
    @patch("app.services.gemini_tts_service._rest", return_value=[])
    def test_provider_is_not_called_when_submitting_state_is_unconfirmed(
        self, rest, generate, admission
    ):
        with self.assertRaises(HTTPException):
            service.generate_and_store_speech(
                self.settings, "00000000-0000-0000-0000-000000000001",
                quote_id="00000000-0000-0000-0000-000000000002", text="Привет мир")
        generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
