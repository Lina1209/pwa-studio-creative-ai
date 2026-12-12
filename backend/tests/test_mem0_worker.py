import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services.mem0_worker import Mem0OutboxWorker


OWNER = "12345678-1234-4234-8234-123456789abc"
NOTE = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
MEMORY = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
CLAIM = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


class FakeResponse:
    def __init__(self, payload=None):
        self.payload = payload
        self.content = b"{}" if payload is not None else b""

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeAdapter:
    ready = True

    def __init__(self):
        self.calls = []
        self.remote_rows = []

    def upsert_note_idempotent(self, user_id, assistant_id, note_id, content, category,
                               *, consent_version=0, before_request=None):
        self.calls.append(("upsert", user_id, assistant_id, note_id, consent_version))
        before_request()
        return {"id": MEMORY}

    def delete_namespace(self, user_id, assistant_id, *, consent_version=0, before_request=None):
        self.calls.append(("delete_namespace", user_id, assistant_id, consent_version))
        before_request()
        return {}

    def list_memories(self, *args, **kwargs):
        self.calls.append(("list",))
        kwargs["before_request"]()
        return self.remote_rows

    def delete_memory(self, *args, **kwargs):
        self.calls.append(("delete", kwargs.get("consent_version", 0)))
        kwargs["before_request"]()
        return {}


class Mem0WorkerTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="service-role-test-key",
        )
        self.adapter = FakeAdapter()
        self.worker = Mem0OutboxWorker(self.settings, self.adapter)

    @patch("app.services.mem0_worker.httpx.request")
    def test_upsert_reads_canonical_note_and_saves_generation_mapping(self, request):
        request.side_effect = [
            FakeResponse([{
                "id": 101, "user_id": OWNER, "assistant_id": "kati",
                "event_type": "upsert_note", "source_note_id": NOTE,
                "payload": {"consent_version": 2}, "claim_token": CLAIM,
            }]),
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse([{"id": NOTE, "category": "project", "content": "Canonical project note"}]),
            FakeResponse(True),  # lease heartbeat before Mem0 request
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(True),  # lease heartbeat before mapping write
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(None),  # map upsert RPC
            FakeResponse(True),  # complete RPC
        ]
        result = self.worker.process_batch()
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["outcomes"], {"synced": 1})
        self.assertEqual(self.adapter.calls[0], ("upsert", OWNER, "kati", NOTE, 2))
        map_call = request.call_args_list[7]
        self.assertTrue(map_call.args[1].endswith("/rpc/mem0_set_memory_map"))
        self.assertEqual(map_call.kwargs["json"]["p_consent_version"], 2)
        self.assertEqual(map_call.kwargs["json"]["p_mem0_memory_id"], MEMORY)


    @patch("app.services.mem0_worker.httpx.request")
    def test_namespace_rebuild_reads_canonical_notes_and_reconciles_remote_scope(self, request):
        request.side_effect = [
            FakeResponse([{
                "id": 104, "user_id": OWNER, "assistant_id": "pixel",
                "event_type": "sync_namespace",
                "payload": {"consent_version": 2}, "claim_token": CLAIM,
            }]),
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse([{"id": NOTE, "category": "workflow", "content": "Canonical workflow"}]),
            FakeResponse(True),  # heartbeat before Mem0 upsert
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(True),  # heartbeat before mapping
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(None),  # generation-scoped map
            FakeResponse(True),  # heartbeat before final remote list
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(True),  # complete
        ]
        result = self.worker.process_batch()
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["outcomes"], {"namespace_synced": 1})
        self.assertEqual(self.adapter.calls[0], ("upsert", OWNER, "pixel", NOTE, 2))
        self.assertEqual(self.adapter.calls[1], ("list",))

    @patch("app.services.mem0_worker.httpx.request")
    def test_stale_upsert_is_skipped_without_calling_mem0(self, request):
        request.side_effect = [
            FakeResponse([{
                "id": 102, "user_id": OWNER, "assistant_id": "kati",
                "event_type": "upsert_note", "source_note_id": NOTE,
                "payload": {"consent_version": 1}, "claim_token": CLAIM,
            }]),
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(True),
        ]
        result = self.worker.process_batch()
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["outcomes"], {"stale_skipped": 1})
        self.assertEqual(self.adapter.calls, [])

    @patch("app.services.mem0_worker.httpx.request")
    def test_delayed_opt_out_deletes_only_previous_generation(self, request):
        request.side_effect = [
            FakeResponse([{
                "id": 103, "user_id": OWNER, "assistant_id": "kati",
                "event_type": "delete_namespace",
                "payload": {"consent_version": 1, "target_consent_version": 0},
                "claim_token": CLAIM,
            }]),
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(True),  # lease heartbeat
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(0),  # clear only generation 0 mapping
            FakeResponse(True),
        ]
        result = self.worker.process_batch()
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["outcomes"], {"old_generation_deleted": 1})
        self.assertEqual(self.adapter.calls, [("delete_namespace", OWNER, "kati", 0)])
        clear_call = request.call_args_list[4]
        self.assertEqual(clear_call.kwargs["json"]["p_consent_version"], 0)

    @patch("app.services.mem0_worker.httpx.request")
    def test_disabled_adapter_does_not_claim_or_touch_queue(self, request):
        self.adapter.ready = False
        result = self.worker.process_batch()
        self.assertEqual(result, {
            "claimed": 0, "completed": 0, "retried": 0, "disabled": True,
        })
        request.assert_not_called()


    @patch("app.services.mem0_worker.httpx.request")
    def test_delete_note_uses_active_consent_generation(self, request):
        request.side_effect = [
            FakeResponse([{
                "id": 105, "user_id": OWNER, "assistant_id": "kati",
                "event_type": "delete_note", "source_note_id": NOTE,
                "payload": {"consent_version": 2}, "claim_token": CLAIM,
            }]),
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse([{"mem0_memory_id": MEMORY}]),  # generation-scoped mapping
            FakeResponse(True),  # lease heartbeat before list
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(True),  # lease heartbeat before delete
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(None),  # delete mapping
            FakeResponse(True),  # complete
        ]
        result = self.worker.process_batch()
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["outcomes"], {"note_deleted": 1})
        self.assertEqual(self.adapter.calls, [("list",), ("delete", 2)])

    @patch("app.services.mem0_worker.httpx.request")
    def test_namespace_orphan_cleanup_uses_active_consent_generation(self, request):
        self.adapter.remote_rows = [{
            "id": MEMORY, "user_id": f"pwa:{OWNER}:kati:v2", "agent_id": "kati",
            "metadata": {"source_note_id": NOTE, "consent_version": 2},
        }]
        request.side_effect = [
            FakeResponse([{
                "id": 106, "user_id": OWNER, "assistant_id": "kati",
                "event_type": "sync_namespace",
                "payload": {"consent_version": 2}, "claim_token": CLAIM,
            }]),
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse([]),  # no canonical notes
            FakeResponse(True),  # lease heartbeat before remote list
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(True),  # lease heartbeat before remote delete
            FakeResponse([{"enabled": True, "consent_version": 2}]),
            FakeResponse(None),  # clear orphan mapping
            FakeResponse(True),  # complete
        ]
        result = self.worker.process_batch()
        self.assertEqual(result["completed"], 1)
        self.assertEqual(result["outcomes"], {"namespace_synced": 1})
        self.assertEqual(self.adapter.calls, [("list",), ("delete", 2)])


if __name__ == "__main__":
    unittest.main()
