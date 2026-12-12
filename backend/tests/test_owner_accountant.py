import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException, Response
from app.services.owner_accountant_service import collect_owner_finance_snapshot
from app.services.graphiti_adapter import GraphitiMcpAdapter, _group
from app.services.graphify_index_service import search_graphify_index
from app import main
from app.services.auth import StudioUser, require_owner_finance, require_owner_workspace, require_admin


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code
    def raise_for_status(self):
        if self.status_code >= 400:
            import httpx
            request = httpx.Request("GET", "https://example.supabase.co")
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError("failed", request=request, response=response)
    def json(self):
        return self.payload


class OwnerAccountantServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-only",
        )
        self.now = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)

    @patch("app.services.owner_accountant_service.httpx.get")
    def test_missing_canonical_source_is_unknown_not_zero(self, get):
        get.side_effect = [
            FakeResponse([], 404), FakeResponse([], 404), FakeResponse([], 404),
            FakeResponse([], 404), FakeResponse([], 404), FakeResponse([], 404),
        ]
        report = collect_owner_finance_snapshot(self.settings, now=self.now)
        self.assertEqual(report["status"], "not_ready")
        self.assertEqual(report["completeness"], "unavailable")
        self.assertEqual(report["confidence"], 0.0)
        self.assertIn("provider_spend_reservations", report["missing_sources"])
        self.assertNotIn("totals", report)

    @patch("app.services.owner_accountant_service.httpx.get")
    def test_snapshot_uses_actual_spend_and_separates_open_holds_and_credit_liability(self, get):
        get.side_effect = [
            FakeResponse([
                {"provider":"deepseek","amount_usd":"1.00","actual_cost_usd":"1.25","status":"settled","created_at":"2026-12-12T10:00:00Z"},
                {"provider":"deepseek","amount_usd":"0.50","actual_cost_usd":None,"status":"reserved","created_at":"2026-12-12T10:30:00Z"},
                {"provider":"deepseek","amount_usd":"0.20","actual_cost_usd":None,"status":"uncertain","created_at":"2026-12-12T10:45:00Z"},
            ]),
            FakeResponse([{"provider":"deepseek","daily_limit_usd":"5","monthly_limit_usd":"50","enabled":True}]),
            FakeResponse([{"paid_generation_enabled":False,"provider_enabled":{"deepseek":False},"updated_at":"2026-12-12T10:00:00Z"}]),
            FakeResponse([{"entry_type":"refund","amount_credits":25,"created_at":"2026-12-12T11:00:00Z"}]),
            FakeResponse([{"lot_type":"purchased","remaining_credits":1000,"reserved_credits":100,"expires_at":None,"created_at":"2026-12-01T00:00:00Z"}]),
            FakeResponse([{"provider":"deepseek","total_tokens":200,"created_at":"2026-12-12T11:00:00Z"}]),
        ]
        report = collect_owner_finance_snapshot(self.settings, now=self.now)
        self.assertEqual(report["status"], "available")
        self.assertEqual(report["completeness"], "partial")
        self.assertEqual(report["totals"]["actual_spend_today_usd"], "1.250000")
        self.assertEqual(report["totals"]["open_provider_reservations_usd"], "0.700000")
        self.assertEqual(report["totals"]["stale_provider_reservations_over_15m"], 2)
        self.assertEqual(report["totals"]["credit_liability_credits"], 1000)
        self.assertEqual(report["totals"]["reserved_credits"], 100)
        self.assertEqual(report["totals"]["available_credits"], 900)
        self.assertEqual(report["totals"]["ai_tokens_7d"], 200)
        self.assertEqual(report["credit_flows_7d"]["refund"], 25)
        self.assertTrue(any("старше 15 минут" in item["title"] for item in report["recommendations"]))
        self.assertNotIn("user_id", json.dumps(report))
        self.assertEqual(report["provider_balances"]["status"], "unverified")
        self.assertFalse(report["financial_controls"]["paid_generation_enabled"])
        self.assertEqual(report["revenue"]["status"], "not_connected")
        self.assertEqual(report["providers"][0]["provider_balance"], "unverified")

    def test_disabled_accountant_returns_release_gates_without_financial_values(self):
        owner = StudioUser(
            "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "owner@example.com", "admin", "aal2", 2_000_000_000
        )
        with patch.object(main.settings, "owner_accountant_enabled", False), \
             patch.object(main, "audit_owner_access") as audit:
            result = main.owner_accountant_briefing(Response(), owner)
        self.assertEqual(result["status"], "disabled")
        self.assertNotIn("totals", result)
        self.assertEqual(result["release_gates"]["financial_mutations"], "disabled_by_default")
        self.assertTrue(result["recommendations"])
        self.assertEqual(result["integrations"]["graphify"], "available")
        audit.assert_called_once()

    def test_accountant_routes_require_fresh_owner_finance_dependency(self):
        expected = {
            ("/api/owner/finance/accountant/briefing", "GET"),
            ("/api/owner/finance/accountant/chat", "POST"),
        }
        found = set()
        for route in main.app.routes:
            path = getattr(route, "path", None)
            methods = getattr(route, "methods", set()) or set()
            for method in methods:
                if (path, method) in expected:
                    found.add((path, method))
                    dependencies = {item.call for item in route.dependant.dependencies}
                    self.assertIn(require_owner_finance, dependencies)
                    self.assertNotIn(require_admin, dependencies)
        self.assertEqual(found, expected)

    def test_finance_memory_access_requires_owner_mfa_and_is_audited(self):
        owner = StudioUser(
            "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
            "owner@example.com", "admin", "aal2", 2_000_000_000
        )
        with patch.object(main, "require_owner_workspace") as owner_gate, \
             patch.object(main, "require_owner_finance") as mfa_gate, \
             patch.object(main, "audit_owner_access") as audit:
            main._owner_memory_access("finance_auditor", owner)
            owner_gate.assert_called_once_with(owner)
            mfa_gate.assert_called_once_with(owner)
            audit.assert_called_once_with(
                main.settings, owner.user_id, "owner.finance.read", "accountant_memory"
            )

    def test_pixel_chat_is_owner_uuid_only_not_generic_admin(self):
        route = next(
            route for route in main.app.routes
            if getattr(route, "path", None) == "/api/assistants/pixel/chat"
        )
        dependencies = {item.call for item in route.dependant.dependencies}
        self.assertIn(require_owner_workspace, dependencies)
        self.assertNotIn(require_admin, dependencies)

    @patch("app.services.owner_accountant_service.httpx.get")
    def test_unknown_provider_and_truncated_journal_are_explicit(self, get):
        spend_rows = [
            {"provider":"custom-provider","amount_usd":"0.1","actual_cost_usd":"0.1","status":"settled","created_at":"2026-12-12T10:00:00Z"}
            for _ in range(1000)
        ]
        get.side_effect = [
            FakeResponse(spend_rows),
            FakeResponse([{"provider":"deepseek","daily_limit_usd":"5","monthly_limit_usd":"50","enabled":True}]),
            FakeResponse([{"paid_generation_enabled":False,"provider_enabled":{},"updated_at":"2026-12-12T10:00:00Z"}]),
            FakeResponse([]),
            FakeResponse([{"lot_type":"purchased","remaining_credits":1000,"reserved_credits":0,"expires_at":None,"created_at":"2026-12-01T00:00:00Z"}]),
            FakeResponse([{"provider":"custom-provider","total_tokens":5,"created_at":"2026-12-12T11:00:00Z"}]),
        ]
        report = collect_owner_finance_snapshot(self.settings, now=self.now)
        self.assertIn("provider_spend_reservations", report["truncated_sources"])
        self.assertEqual(report["confidence"], 0.75)
        self.assertIn("custom-provider", {row["provider"] for row in report["providers"]})

    @patch("app.services.owner_accountant_service.httpx.get")
    def test_budget_thresholds_raise_warning_at_80_and_critical_at_90(self, get):
        for cost, expected in (("4.0", "warning"), ("4.5", "critical"), ("5.5", "critical")):
            get.side_effect = [
                FakeResponse([{"provider":"deepseek","amount_usd":cost,"actual_cost_usd":cost,"status":"settled","created_at":"2026-12-12T10:00:00Z"}]),
                FakeResponse([{"provider":"deepseek","daily_limit_usd":"5","monthly_limit_usd":"50","enabled":True}]),
                FakeResponse([{"paid_generation_enabled":False,"provider_enabled":{},"updated_at":"2026-12-12T10:00:00Z"}]),
                FakeResponse([]),
                FakeResponse([{"lot_type":"purchased","remaining_credits":100,"reserved_credits":0,"expires_at":None,"created_at":"2026-12-01T00:00:00Z"}]),
                FakeResponse([]),
            ]
            report = collect_owner_finance_snapshot(self.settings, now=self.now)
            budget_alerts = [r for r in report["recommendations"] if "deepseek" in r["title"] and "бюджета" in r["title"]]
            self.assertTrue(budget_alerts)
            self.assertEqual(budget_alerts[0]["severity"], expected)

    def test_graphiti_group_is_bound_to_verified_owner_and_assistant(self):
        owner = "12345678-1234-4234-8234-123456789abc"
        self.assertEqual(_group(owner, "finance_auditor"), "pwa:" + owner + ":finance_auditor")
        with self.assertRaises(HTTPException):
            _group("not-a-uuid", "finance_auditor")
        with self.assertRaises(HTTPException):
            _group(owner, "unknown")

    def test_graphiti_is_dormant_by_default(self):
        adapter = GraphitiMcpAdapter(SimpleNamespace(graphiti_enabled=False))
        self.assertFalse(adapter.ready)
        self.assertEqual(adapter.search_facts("12345678-1234-4234-8234-123456789abc", "finance_auditor", "budget"), [])

    def test_bundled_graphify_index_loads_from_compressed_read_only_artifact(self):
        from app.core.config import Settings
        settings = Settings()
        result = search_graphify_index(settings.graphify_index_path, "owner_accountant_service", limit=8)
        self.assertEqual(result["status"], "available")
        self.assertTrue(any("owner_accountant" in item["path"] for item in result["nodes"]))
        self.assertTrue(result["edges"])

    def test_graphify_index_is_optional_bounded_and_read_only(self):
        self.assertEqual(search_graphify_index(None, "finance")["status"], "not_configured")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "graph.json"
            path.write_text(json.dumps({
                "nodes": [
                    {"id":"budget","label":"provider_budget_service","source_file":"backend/app/services/provider_budget_service.py","community_name":"provider budgets"},
                    {"id":"image","label":"image_service","source_file":"backend/app/services/image_service.py","community_name":"image generation"}
                ],
                "links": [{"source":"budget","target":"image","relation":"calls"}]
            }), encoding="utf-8")
            result = search_graphify_index(str(path), "provider budget")
            self.assertEqual(result["status"], "available")
            self.assertEqual(len(result["nodes"]), 1)
            self.assertEqual(result["nodes"][0]["name"], "provider_budget_service")
            self.assertEqual(result["edges"][0]["relation"], "calls")


if __name__ == "__main__":
    unittest.main()
