import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.financial_reconciliation_service import list_financial_reconciliation_candidates


class FinancialReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test",
        )

    @patch("app.services.financial_reconciliation_service.httpx.get")
    def test_correlates_stale_credit_and_provider_holds_read_only(self, get):
        credit = [{
            "quote_id": "quote-1", "user_id": "user-1", "amount_credits": 7,
            "status": "reserved", "operation_type": "image_generation",
            "created_at": "2026-12-10T10:00:00+00:00",
        }]
        spend = [{
            "quote_id": "quote-1", "provider": "gemini", "owner_id": "user-1",
            "amount_usd": 0.067, "status": "reserved",
            "created_at": "2026-12-10T10:00:01+00:00", "note": None,
        }]
        get.side_effect = [
            type("Response", (), {"json": lambda self: credit, "raise_for_status": lambda self: None})(),
            type("Response", (), {"json": lambda self: spend, "raise_for_status": lambda self: None})(),
        ]
        result = list_financial_reconciliation_candidates(self.settings, stale_after_minutes=15, limit=20)
        self.assertTrue(result["read_only"])
        self.assertEqual(result["count"], 1)
        item = result["items"][0]
        self.assertEqual(item["quote_id"], "quote-1")
        self.assertEqual(item["credits_held"], 7)
        self.assertEqual(item["provider_usd_reserved"], 0.067)
        self.assertTrue(item["needs_review"])
        self.assertEqual(item["review_reason"], "stale_matching_reservations")
        self.assertEqual(get.call_count, 2)
        self.assertEqual(get.call_args_list[0].kwargs["params"]["status"], "eq.reserved")
        self.assertEqual(get.call_args_list[1].kwargs["params"]["status"], "in.(reserved,uncertain)")

    @patch("app.services.financial_reconciliation_service.httpx.get")
    def test_flags_missing_provider_or_credit_reservation(self, get):
        credit = [{
            "quote_id": "credit-only", "user_id": "user-1", "amount_credits": 11,
            "status": "reserved", "operation_type": "image_generation",
            "created_at": "2026-12-10T10:00:00+00:00",
        }]
        spend = [{
            "quote_id": "provider-only", "provider": "gemini", "owner_id": "user-2",
            "amount_usd": 0.101, "status": "uncertain",
            "created_at": "2026-12-10T09:00:00+00:00", "note": "timeout",
        }]
        get.side_effect = [
            type("Response", (), {"json": lambda self: credit, "raise_for_status": lambda self: None})(),
            type("Response", (), {"json": lambda self: spend, "raise_for_status": lambda self: None})(),
        ]
        result = list_financial_reconciliation_candidates(self.settings)
        by_quote = {row["quote_id"]: row for row in result["items"]}
        self.assertEqual(by_quote["credit-only"]["review_reason"], "missing_provider_reservation")
        self.assertEqual(by_quote["provider-only"]["review_reason"], "missing_credit_reservation")
        self.assertTrue(all(row["needs_review"] for row in result["items"]))

    @patch("app.services.financial_reconciliation_service.httpx.get")
    def test_flags_settled_provider_with_still_reserved_credits(self, get):
        credit = [{
            "quote_id": "mismatch", "user_id": "user-1", "amount_credits": 7,
            "status": "reserved", "operation_type": "image_generation",
            "created_at": "2026-12-10T10:00:00+00:00",
        }]
        spend = [{
            "quote_id": "mismatch", "provider": "gemini", "owner_id": "user-1",
            "amount_usd": 0.067, "status": "settled",
            "created_at": "2026-12-10T10:00:01+00:00", "note": None,
        }]
        get.side_effect = [
            type("Response", (), {"json": lambda self: credit, "raise_for_status": lambda self: None})(),
            type("Response", (), {"json": lambda self: spend, "raise_for_status": lambda self: None})(),
        ]
        result = list_financial_reconciliation_candidates(self.settings)
        self.assertEqual(result["items"][0]["review_reason"], "provider_status_mismatch")
        self.assertEqual(result["items"][0]["provider_status"], "settled")
        self.assertEqual(result["items"][0]["credit_status"], "reserved")


    @patch("app.services.financial_reconciliation_service.httpx.get")
    def test_terminal_provider_rows_cannot_fill_open_hold_candidate_window(self, get):
        credit = [{
            "quote_id": "live-credit", "user_id": "user-1", "amount_credits": 9,
            "status": "reserved", "operation_type": "image_generation",
            "created_at": "2026-12-10T10:00:00+00:00",
        }]
        # A real PostgREST query with status=in.(reserved,uncertain) excludes
        # arbitrarily many old settled/released rows before applying the limit.
        spend = [{
            "quote_id": "live-provider", "provider": "gemini", "owner_id": "user-2",
            "amount_usd": 0.09, "status": "uncertain",
            "created_at": "2026-12-10T09:00:00+00:00", "note": "timeout",
        }]
        get.side_effect = [
            type("Response", (), {"json": lambda self: credit, "raise_for_status": lambda self: None})(),
            type("Response", (), {"json": lambda self: spend, "raise_for_status": lambda self: None})(),
        ]
        result = list_financial_reconciliation_candidates(self.settings, limit=1)
        self.assertEqual({row["quote_id"] for row in result["items"]}, {"live-provider"})
        self.assertEqual(get.call_args_list[1].kwargs["params"]["status"], "in.(reserved,uncertain)")
        self.assertEqual(get.call_args_list[1].kwargs["params"]["limit"], "1")

    def test_rejects_unsafe_bounds(self):
        with self.assertRaises(HTTPException) as short:
            list_financial_reconciliation_candidates(self.settings, stale_after_minutes=1)
        self.assertEqual(short.exception.status_code, 422)
        with self.assertRaises(HTTPException) as large:
            list_financial_reconciliation_candidates(self.settings, limit=1000)
        self.assertEqual(large.exception.status_code, 422)

    @patch("app.services.financial_reconciliation_service.httpx.get")
    def test_database_failure_fails_closed(self, get):
        get.side_effect = httpx.ConnectError("offline")
        with self.assertRaises(HTTPException) as caught:
            list_financial_reconciliation_candidates(self.settings)
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
