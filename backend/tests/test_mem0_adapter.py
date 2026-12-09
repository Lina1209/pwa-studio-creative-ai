import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services.mem0_adapter import Mem0OssAdapter, _namespace


class FakeResponse:
    def __init__(self, payload=None):
        self.payload = payload if payload is not None else {"results": []}
        self.content = b"{}" if self.payload is not None else b""

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class Mem0AdapterTests(unittest.TestCase):
    def setUp(self):
        self.owner = "12345678-1234-4234-8234-123456789abc"
        self.settings = SimpleNamespace(
            mem0_enabled=True,
            mem0_base_url="http://mem0.internal:8888",
            mem0_api_key="test-only-key",
        )

    def test_namespace_is_unique_per_owner_and_assistant(self):
        kati, ka = _namespace(self.owner, "kati")
        pixel, pa = _namespace(self.owner, "pixel")
        other, _ = _namespace("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "kati")
        self.assertEqual((ka, pa), ("kati", "pixel"))
        self.assertEqual(len({kati, pixel, other}), 3)

    def test_consent_generations_use_distinct_remote_namespaces(self):
        first, _ = _namespace(self.owner, "kati", 0)
        after_opt_out, _ = _namespace(self.owner, "kati", 1)
        after_reconsent, _ = _namespace(self.owner, "kati", 2)
        self.assertEqual(first, "pwa:" + self.owner + ":kati:v0")
        self.assertEqual(after_opt_out, "pwa:" + self.owner + ":kati:v1")
        self.assertEqual(after_reconsent, "pwa:" + self.owner + ":kati:v2")
        self.assertEqual(len({first, after_opt_out, after_reconsent}), 3)
        with self.assertRaises(HTTPException):
            _namespace(self.owner, "kati", -1)
        with self.assertRaises(HTTPException):
            _namespace(self.owner, "kati", True)

    @patch("app.services.mem0_adapter.httpx.request")
    def test_old_generation_namespace_delete_cannot_target_new_generation(self, request):
        request.return_value = FakeResponse()
        adapter = Mem0OssAdapter(self.settings)
        adapter.delete_namespace(self.owner, "kati", consent_version=1)
        self.assertEqual(request.call_args.kwargs["params"], {
            "user_id": "pwa:" + self.owner + ":kati:v1",
            "agent_id": "kati",
        })
        self.assertNotEqual(
            request.call_args.kwargs["params"]["user_id"],
            "pwa:" + self.owner + ":kati:v2",
        )

    def test_invalid_owner_and_assistant_are_rejected(self):
        with self.assertRaises(HTTPException):
            _namespace("not-a-uuid", "kati")
        with self.assertRaises(HTTPException):
            _namespace(self.owner, "unknown")

    @patch("app.services.mem0_adapter.httpx.request")
    def test_add_uses_manual_note_mode_and_namespace(self, request):
        request.return_value = FakeResponse()
        Mem0OssAdapter(self.settings).add_note(
            self.owner, "kati", "note-123", "Keep character design", "project"
        )
        payload = request.call_args.kwargs["json"]
        self.assertEqual(
            request.call_args.args[:2],
            ("POST", "http://mem0.internal:8888/memories"),
        )
        self.assertEqual(payload["user_id"], "pwa:" + self.owner + ":kati:v0")
        self.assertEqual(payload["agent_id"], "kati")
        self.assertFalse(payload["infer"])
        self.assertEqual(payload["metadata"]["source_note_id"], "note-123")
        self.assertEqual(
            request.call_args.kwargs["headers"]["X-API-Key"], "test-only-key"
        )

    @patch("app.services.mem0_adapter.httpx.request")
    def test_finance_auditor_uses_its_own_namespace_for_add_and_search(self, request):
        request.return_value = FakeResponse()
        adapter = Mem0OssAdapter(self.settings)
        adapter.add_note(self.owner, "finance_auditor", "note-fin-1", "Remember monthly close workflow", "workflow")
        add_payload = request.call_args.kwargs["json"]
        self.assertEqual(add_payload["user_id"], "pwa:" + self.owner + ":finance_auditor:v0")
        self.assertEqual(add_payload["agent_id"], "finance_auditor")
        adapter.search(self.owner, "finance_auditor", "monthly close")
        search_payload = request.call_args.kwargs["json"]
        self.assertEqual(search_payload["user_id"], "pwa:" + self.owner + ":finance_auditor:v0")
        self.assertEqual(search_payload["agent_id"], "finance_auditor")

    @patch("app.services.mem0_adapter.httpx.request")
    def test_idempotent_upsert_updates_exact_source_match_instead_of_adding(self, request):
        memory_id = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
        request.side_effect = [
            FakeResponse({"results": [{
                "id": memory_id,
                "memory": "Old version",
                "metadata": {"source_note_id": "note-42", "consent_version": 3},
            }]}),
            FakeResponse({"id": memory_id, "memory": "New version"}),
        ]
        result = Mem0OssAdapter(self.settings).upsert_note_idempotent(
            self.owner, "kati", "note-42", "New version", "project",
            consent_version=3,
        )
        self.assertEqual(result["id"], memory_id)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args_list[0].args[:2], (
            "GET", "http://mem0.internal:8888/memories"
        ))
        self.assertEqual(request.call_args_list[1].args[:2], (
            "PUT", "http://mem0.internal:8888/memories/" + memory_id
        ))
        self.assertEqual(request.call_args_list[1].kwargs["json"]["metadata"]["consent_version"], 3)

    @patch("app.services.mem0_adapter.httpx.request")
    def test_idempotent_upsert_reconciles_duplicates_by_exact_id(self, request):
        first = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        second = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        request.side_effect = [
            FakeResponse({"results": [
                {"id": second, "metadata": {"source_note_id": "note-7"}},
                {"id": first, "metadata": {"source_note_id": "note-7"}},
            ]}),
            FakeResponse({"id": first}),
            FakeResponse({}),
        ]
        Mem0OssAdapter(self.settings).upsert_note_idempotent(
            self.owner, "pixel", "note-7", "Reconciled note", "workflow",
            consent_version=2,
        )
        self.assertEqual(request.call_count, 3)
        self.assertEqual(request.call_args_list[1].args[:2], (
            "PUT", "http://mem0.internal:8888/memories/" + first
        ))
        self.assertEqual(request.call_args_list[2].args[:2], (
            "DELETE", "http://mem0.internal:8888/memories/" + second
        ))

    @patch("app.services.mem0_adapter.httpx.request")
    def test_search_clamps_limit_and_keeps_assistant_scope(self, request):
        request.return_value = FakeResponse()
        self.assertEqual(
            Mem0OssAdapter(self.settings).search(
                self.owner, "pixel", "project", limit=999
            ),
            [],
        )
        payload = request.call_args.kwargs["json"]
        self.assertEqual(payload["user_id"], "pwa:" + self.owner + ":pixel:v0")
        self.assertEqual(payload["agent_id"], "pixel")
        self.assertEqual(payload["limit"], 8)
        self.assertEqual(request.call_args.args[:2], (
            "POST", "http://mem0.internal:8888/search"
        ))

    @patch("app.services.mem0_adapter.httpx.request")
    def test_update_uses_single_memory_endpoint_and_validated_id(self, request):
        request.return_value = FakeResponse()
        memory_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        Mem0OssAdapter(self.settings).update_memory(
            self.owner, "kati", memory_id, "Updated note", {"source_note_id": "note-1"}
        )
        self.assertEqual(request.call_args.args[:2], (
            "PUT", "http://mem0.internal:8888/memories/" + memory_id
        ))
        self.assertEqual(request.call_args.kwargs["json"], {
            "text": "Updated note", "metadata": {"source_note_id": "note-1"}
        })
        with self.assertRaises(HTTPException):
            Mem0OssAdapter(self.settings).delete_memory(self.owner, "kati", "not-a-uuid")

    @patch("app.services.mem0_adapter.httpx.request")
    def test_delete_targets_one_validated_memory_id(self, request):
        request.return_value = FakeResponse()
        memory_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        Mem0OssAdapter(self.settings).delete_memory(self.owner, "pixel", memory_id)
        self.assertEqual(request.call_args.args[:2], (
            "DELETE", "http://mem0.internal:8888/memories/" + memory_id
        ))

    @patch("app.services.mem0_adapter.httpx.request")
    def test_delete_targets_only_one_assistant_namespace(self, request):
        request.return_value = FakeResponse()
        Mem0OssAdapter(self.settings).delete_namespace(self.owner, "finance_auditor")
        self.assertEqual(request.call_args.args[:2], (
            "DELETE", "http://mem0.internal:8888/memories"
        ))
        self.assertEqual(
            request.call_args.kwargs["params"],
            {
                "user_id": "pwa:" + self.owner + ":finance_auditor:v0",
                "agent_id": "finance_auditor",
            },
        )

    @patch("app.services.mem0_adapter.httpx.request")
    def test_remote_failure_does_not_leak_provider_body(self, request):
        response = httpx.Response(
            500, request=httpx.Request("GET", "http://mem0.internal"),
            text="sensitive internal provider diagnostics",
        )
        request.return_value = response
        with self.assertRaises(HTTPException) as raised:
            Mem0OssAdapter(self.settings).search(self.owner, "kati", "hello")
        self.assertEqual(raised.exception.status_code, 503)
        self.assertNotIn("sensitive", str(raised.exception.detail))

    @patch("app.services.mem0_adapter.httpx.request")
    def test_disabled_adapter_makes_no_network_request(self, request):
        settings = SimpleNamespace(
            mem0_enabled=False, mem0_base_url=None, mem0_api_key=None
        )
        adapter = Mem0OssAdapter(settings)
        self.assertFalse(adapter.ready)
        self.assertIsNone(
            adapter.add_note(self.owner, "kati", "note-1", "x", "other")
        )
        self.assertEqual(adapter.search(self.owner, "kati", "x"), [])
        request.assert_not_called()

    def test_enabled_adapter_requires_endpoint_and_key(self):
        settings = SimpleNamespace(
            mem0_enabled=True, mem0_base_url=None, mem0_api_key=None
        )
        with self.assertRaises(HTTPException):
            Mem0OssAdapter(settings)


if __name__ == "__main__":
    unittest.main()
