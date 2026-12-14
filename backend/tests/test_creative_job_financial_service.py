import unittest
from unittest.mock import patch
from fastapi import HTTPException

from app.core.config import Settings
from app.services.creative_job_financial_service import (
    finish_creative_job_financials,
    reserve_creative_job_financials,
)

OWNER = "11111111-1111-4111-8111-111111111111"
JOB = "22222222-2222-4222-8222-222222222222"
QUOTE = "33333333-3333-4333-8333-333333333333"
IDEMPOTENCY = "44444444-4444-4444-8444-444444444444"


class CreativeJobFinancialServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test",
        )

    @patch("app.services.creative_job_financial_service._rpc")
    def test_reserve_sends_owner_scoped_atomic_binding_payload(self, rpc):
        rpc.return_value = {"quote_id": QUOTE, "status": "reserved"}
        result = reserve_creative_job_financials(
            self.settings, owner_id=OWNER, generation_job_id=JOB,
            quote_id=QUOTE, idempotency_key=IDEMPOTENCY, provider="gemini",
            estimated_credits=7, price_version="usd-cent-v1",
            estimated_cost_usd=0.067, operation_type="image_generation",
            operation_snapshot={"model": "test-model"},
        )
        self.assertEqual(result["status"], "reserved")
        args = rpc.call_args
        self.assertEqual(args.args[1], "reserve_creative_job_financials")
        self.assertEqual(args.args[2]["p_owner_id"], OWNER)
        self.assertEqual(args.args[2]["p_generation_job_id"], JOB)
        self.assertEqual(args.args[2]["p_quote_id"], QUOTE)
        self.assertEqual(args.args[2]["p_estimated_credits"], 7)

    @patch("app.services.creative_job_financial_service._rpc")
    def test_reserve_rejects_unsupported_provider_before_rpc(self, rpc):
        with self.assertRaises(HTTPException) as caught:
            reserve_creative_job_financials(
                self.settings, owner_id=OWNER, generation_job_id=JOB,
                quote_id=QUOTE, idempotency_key=IDEMPOTENCY, provider="doitong",
                estimated_credits=7, price_version="usd-cent-v1",
                estimated_cost_usd=0.067, operation_type="image_generation",
            )
        self.assertEqual(caught.exception.status_code, 422)
        rpc.assert_not_called()

    @patch("app.services.creative_job_financial_service._rpc")
    def test_finish_uncertain_keeps_cost_unset(self, rpc):
        rpc.return_value = {"quote_id": QUOTE, "status": "uncertain"}
        result = finish_creative_job_financials(
            self.settings, quote_id=QUOTE, status="uncertain",
            note="Provider timeout; outcome unknown",
        )
        self.assertEqual(result["status"], "uncertain")
        payload = rpc.call_args.args[2]
        self.assertEqual(payload["p_status"], "uncertain")
        self.assertIsNone(payload["p_actual_cost_usd"])

    @patch("app.services.creative_job_financial_service._rpc")
    def test_settlement_requires_confirmed_actual_cost(self, rpc):
        with self.assertRaises(HTTPException) as caught:
            finish_creative_job_financials(
                self.settings, quote_id=QUOTE, status="settled",
            )
        self.assertEqual(caught.exception.status_code, 422)
        rpc.assert_not_called()

    @patch("app.services.creative_job_financial_service._rpc")
    def test_settlement_can_explicitly_mark_estimated_cost(self, rpc):
        rpc.return_value = {"quote_id": QUOTE, "status": "settled", "cost_basis": "estimated"}
        result = finish_creative_job_financials(
            self.settings, quote_id=QUOTE, status="settled",
            actual_cost_usd=0.067, cost_basis="estimated",
            note="Provider reports no exact receipt",
        )
        self.assertEqual(result["cost_basis"], "estimated")
        self.assertEqual(rpc.call_args.args[2]["p_cost_basis"], "estimated")

    @patch("app.services.creative_job_financial_service._rpc")
    def test_release_cannot_include_actual_cost(self, rpc):
        with self.assertRaises(HTTPException) as caught:
            finish_creative_job_financials(
                self.settings, quote_id=QUOTE, status="released",
                actual_cost_usd=0.067,
            )
        self.assertEqual(caught.exception.status_code, 422)
        rpc.assert_not_called()


    @patch("app.services.creative_job_financial_service._rpc")
    def test_kling_is_accepted_by_finance_binding_contract(self, rpc):
        rpc.return_value = {"quote_id": QUOTE, "status": "reserved"}
        result = reserve_creative_job_financials(
            self.settings, owner_id=OWNER, generation_job_id=JOB,
            quote_id=QUOTE, idempotency_key=IDEMPOTENCY, provider="kling",
            estimated_credits=7, price_version="usd-cent-v1",
            estimated_cost_usd=0.067, operation_type="video_generation",
        )
        self.assertEqual(result["status"], "reserved")
        self.assertEqual(rpc.call_args.args[2]["p_provider"], "kling")

if __name__ == "__main__":
    unittest.main()
