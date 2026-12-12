import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services.mem0_adapter import Mem0OssAdapter, _namespace


class FakeResponse:
    content = b'{"results": []}'

    def raise_for_status(self):
        return None

    def json(self):
        return {"results": []}


class ScopedMemoryResponse(FakeResponse):
    def __init__(self, user_id, agent_id):
        self.user_id = user_id
        self.agent_id = agent_id

    def json(self):
        return {"id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
                "user_id": self.user_id, "agent_id": self.agent_id,
                "memory": "Owned memory", "metadata": {}}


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
        old_generation, _ = _namespace(self.owner, "kati", 0)
        new_generation, _ = _namespace(self.owner, "kati", 1)
        self.assertNotEqual(old_generation, new_generation)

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
        self.assertEqual(payload["metadata"]["consent_version"], 0)
        self.assertEqual(payload["agent_id"], "kati")
        self.assertFalse(payload["infer"])
        self.assertEqual(payload["metadata"]["source_note_id"], "note-123")
        self.assertEqual(
            request.call_args.kwargs["headers"]["X-API-Key"], "test-only-key"
        )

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
        self.assertEqual(payload["filters"]["user_id"], "pwa:" + self.owner + ":pixel:v0")
        self.assertEqual(payload["filters"]["agent_id"], "pixel")
        self.assertEqual(payload["top_k"], 8)
        self.assertEqual(request.call_args.args[:2], (
            "POST", "http://mem0.internal:8888/search"
        ))

    @patch("app.services.mem0_adapter.httpx.request")
    def test_search_accepts_raw_list_response_from_oss_server(self, request):
        class ListResponse(FakeResponse):
            def json(self):
                return [{"memory": "Use draft PRs", "metadata": {"source": "pwa_studio_manual_note"}}]

        request.return_value = ListResponse()
        # Search results must carry the exact tenant and assistant identity.
        request.return_value.json = lambda: [
            {"memory": "Use draft PRs", "user_id": "pwa:" + self.owner + ":kati:v0",
             "agent_id": "kati", "metadata": {"source": "pwa_studio_manual_note"}},
            {"memory": "Foreign note", "user_id": "pwa:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa:kati:v0",
             "agent_id": "kati", "metadata": {}},
        ]
        result = Mem0OssAdapter(self.settings).search(self.owner, "kati", "workflow")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["memory"], "Use draft PRs")


    @patch("app.services.mem0_adapter.httpx.request")
    def test_update_uses_single_memory_endpoint_and_validated_id(self, request):
        memory_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        request.side_effect = [
            ScopedMemoryResponse("pwa:" + self.owner + ":kati:v0", "kati"),
            FakeResponse(),
        ]
        guard_calls = []
        Mem0OssAdapter(self.settings).update_memory(
            self.owner, "kati", memory_id, "Updated note", {"source_note_id": "note-1"},
            before_request=lambda: guard_calls.append("checked"),
        )
        self.assertEqual(guard_calls, ["checked", "checked"])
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
        memory_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        request.side_effect = [
            ScopedMemoryResponse("pwa:" + self.owner + ":pixel:v0", "pixel"),
            FakeResponse(),
        ]
        Mem0OssAdapter(self.settings).delete_memory(self.owner, "pixel", memory_id)
        self.assertEqual(request.call_args.args[:2], (
            "DELETE", "http://mem0.internal:8888/memories/" + memory_id
        ))

    @patch("app.services.mem0_adapter.httpx.request")
    def test_update_rejects_memory_owned_by_another_namespace(self, request):
        memory_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        request.return_value = ScopedMemoryResponse(
            "pwa:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa:kati", "kati"
        )
        with self.assertRaises(HTTPException) as raised:
            Mem0OssAdapter(self.settings).update_memory(
                self.owner, "kati", memory_id, "Cross-tenant write"
            )
        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(request.call_count, 1)  # GET scope check only; no PUT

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


    @patch("app.services.mem0_adapter.httpx.request")
    def test_list_requests_explicit_cap_and_fails_closed_on_full_page(self, request):
        class FullPage(FakeResponse):
            def json(self):
                return {"results": [
                    {"id": str(i), "user_id": "pwa:" + self_owner + ":kati:v0",
                     "agent_id": "kati", "metadata": {}}
                    for i in range(1000)
                ]}

        self_owner = self.owner
        request.return_value = FullPage()
        with self.assertRaises(HTTPException) as raised:
            Mem0OssAdapter(self.settings).list_memories(self.owner, "kati")
        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(request.call_args.args[:2], (
            "GET", "http://mem0.internal:8888/memories"
        ))
        self.assertEqual(request.call_args.kwargs["params"]["top_k"], 1000)


if __name__ == "__main__":
    unittest.main()
