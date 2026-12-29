import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.kling_video_admission_service import admit_kling_video_job

OWNER = "11111111-1111-4111-8111-111111111111"
MEMBER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
JOB = "22222222-2222-4222-8222-222222222222"
QUOTE = "33333333-3333-4333-8333-333333333333"
IDEM = "44444444-4444-4444-8444-444444444444"


class KlingVideoAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            owner_user_id=OWNER,
            kling_video_enabled=True,
            kling_api_key="server-only",
            kling_unit_usd_rate="0.01",
            kling_price_version="verified-2026-12-14",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-db-key",
        )

    @patch("app.services.kling_video_admission_service._rpc")
    def test_configured_owner_skips_only_internal_credit_reservation(self, rpc):
        rpc.return_value = {
            "outcome": "admitted", "job_id": JOB, "financial_link_id": "55555555-5555-4555-8555-555555555555"
        }
        result = admit_kling_video_job(
            self.settings, owner_id=OWNER, video_job_id=JOB, quote_id=QUOTE,
            idempotency_key=IDEM, duration_seconds=12, resolution="1080p",
            operation_snapshot={"scene_count": 3},
        )
        self.assertEqual(result["outcome"], "admitted")
        self.assertTrue(result["owner_credit_exempt"])
        self.assertFalse(result["provider_submitted"])
        self.assertEqual(result["quote"]["estimated_cost_usd"], "0.180000")
        self.assertEqual(rpc.call_count, 1)
        name, payload = rpc.call_args.args[1], rpc.call_args.args[2]
        self.assertEqual(name, "admit_kling_video_generation_job")
        self.assertEqual(payload["p_estimated_credits"], 18)
        self.assertEqual(payload["p_estimated_cost_usd"], "0.180000")
        self.assertEqual(payload["p_operation_snapshot"]["scene_count"], 3)
        self.assertIs(payload["p_operation_snapshot"]["owner_credit_exempt"], True)

    @patch("app.services.kling_video_admission_service._rpc")
    def test_non_owner_keeps_internal_credit_reservation(self, rpc):
        rpc.return_value = {"outcome": "admitted", "job_id": JOB}
        result = admit_kling_video_job(
            self.settings, owner_id=MEMBER, video_job_id=JOB, quote_id=QUOTE,
            idempotency_key=IDEM, duration_seconds=12, resolution="1080p",
        )
        self.assertFalse(result["owner_credit_exempt"])
        self.assertIs(rpc.call_args.args[2]["p_operation_snapshot"]["owner_credit_exempt"], False)

    @patch("app.services.kling_video_admission_service._rpc")
    def test_provider_financial_reservation_failure_stops_admission(self, rpc):
        rpc.side_effect = HTTPException(status_code=503, detail="financial reserve unavailable")
        with self.assertRaises(HTTPException) as caught:
            admit_kling_video_job(
                self.settings, owner_id=OWNER, video_job_id=JOB, quote_id=QUOTE,
                idempotency_key=IDEM, duration_seconds=12, resolution="1080p",
            )
        self.assertEqual(caught.exception.status_code, 503)
        rpc.assert_called_once()

    @patch("app.services.kling_video_admission_service._rpc")
    def test_disabled_provider_fails_before_database_admission(self, rpc):
        settings = Settings(
            owner_user_id=OWNER, kling_video_enabled=False, kling_api_key="server-only",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-db-key",
        )
        with self.assertRaises(HTTPException) as caught:
            admit_kling_video_job(
                settings, owner_id=OWNER, video_job_id=JOB, quote_id=QUOTE,
                idempotency_key=IDEM, duration_seconds=8, resolution="720p",
            )
        self.assertEqual(caught.exception.status_code, 503)
        rpc.assert_not_called()

    @patch("app.services.kling_video_admission_service._rpc")
    def test_missing_verified_rate_fails_before_database_admission(self, rpc):
        settings = Settings(
            owner_user_id=OWNER, kling_video_enabled=True, kling_api_key="server-only",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-db-key",
        )
        with self.assertRaises(HTTPException) as caught:
            admit_kling_video_job(
                settings, owner_id=OWNER, video_job_id=JOB, quote_id=QUOTE,
                idempotency_key=IDEM, duration_seconds=8, resolution="720p",
            )
        self.assertEqual(caught.exception.status_code, 503)
        rpc.assert_not_called()


if __name__ == "__main__":
    unittest.main()
