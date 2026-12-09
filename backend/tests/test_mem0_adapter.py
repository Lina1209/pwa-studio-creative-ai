import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from app.services.mem0_adapter import Mem0OssAdapter, _namespace

class FakeResponse:
    content = b'{"results": []}'
    def raise_for_status(self): return None
    def json(self): return {"results": []}

class Mem0AdapterTests(unittest.TestCase):
    def setUp(self):
        self.owner = "12345678-1234-4234-8234-123456789abc"
        self.settings = SimpleNamespace(mem0_enabled=True, mem0_base_url="http://mem0.internal:8888", mem0_api_key="test-only-key")

    def test_namespace_is_unique_per_owner_and_assistant(self):
        kati, ka = _namespace(self.owner, "kati")
        pixel, pa = _namespace(self.owner, "pixel")
        other, _ = _namespace("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "kati")
        self.assertEqual((ka, pa), ("kati", "pixel"))
        self.assertEqual(len({kati, pixel, other}), 3)

    def test_invalid_owner_and_assistant_are_rejected(self):
        with self.assertRaises(HTTPException): _namespace("not-a-uuid", "kati")
        with self.assertRaises(HTTPException): _namespace(self.owner, "unknown")

    @patch("app.services.mem0_adapter.httpx.request")
    def test_add_uses_manual_note_mode_and_namespace(self, request):
        request.return_value = FakeResponse()
        Mem0OssAdapter(self.settings).add_note(self.owner, "kati", "note-123", "Keep character design", "project")
        payload = request.call_args.kwargs["json"]
        self.assertEqual(request.call_args.args[:2], ("POST", "http://mem0.internal:8888/memories"))
        self.assertEqual(payload["user_id"], "pwa:" + self.owner + ":kati")
        self.assertEqual(payload["agent_id"], "kati")
        self.assertFalse(payload["infer"])
        self.assertEqual(payload["metadata"]["source_note_id"], "note-123")

    @patch("app.services.mem0_adapter.httpx.request")
    def test_search_clamps_limit_and_keeps_assistant_scope(self, request):
        request.return_value = FakeResponse()
        self.assertEqual(Mem0OssAdapter(self.settings).search(self.owner, "pixel", "project", limit=999), [])
        payload = request.call_args.kwargs["json"]
        self.assertEqual(payload["user_id"], "pwa:" + self.owner + ":pixel")
        self.assertEqual(payload["agent_id"], "pixel")
        self.assertEqual(payload["limit"], 8)

    @patch("app.services.mem0_adapter.httpx.request")
    def test_disabled_adapter_makes_no_network_request(self, request):
        settings = SimpleNamespace(mem0_enabled=False, mem0_base_url=None, mem0_api_key=None)
        adapter = Mem0OssAdapter(settings)
        self.assertFalse(adapter.ready)
        self.assertIsNone(adapter.add_note(self.owner, "kati", "note-1", "x", "other"))
        self.assertEqual(adapter.search(self.owner, "kati", "x"), [])
        request.assert_not_called()

    def test_enabled_adapter_requires_endpoint_and_key(self):
        settings = SimpleNamespace(mem0_enabled=True, mem0_base_url=None, mem0_api_key=None)
        with self.assertRaises(HTTPException): Mem0OssAdapter(settings)

if __name__ == "__main__": unittest.main()