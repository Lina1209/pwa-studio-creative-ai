import unittest

import httpx
from types import SimpleNamespace
from unittest.mock import patch

from app.services.assistant_memory_retrieval import retrieve_assistant_memory_context


class FakeResponse:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        return None

    def json(self):
        return self.rows


class AssistantMemoryRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            mem0_enabled=True,
            mem0_base_url="http://mem0.internal",
            mem0_api_key="test-only",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_only",
        )
        self.user_id = "12345678-1234-4234-8234-123456789abc"
        self.valid_memory = {
            "memory": "Keep the character's red hair",
            "metadata": {
                "source": "pwa_studio_manual_note",
                "category": "project",
                "consent_version": 3,
            },
        }

    @patch("app.services.assistant_memory_retrieval.Mem0OssAdapter")
    @patch("app.services.assistant_memory_retrieval.httpx.get")
    def test_search_is_scoped_to_current_consent_generation(self, get, adapter_cls):
        get.return_value = FakeResponse([{"enabled": True, "mem0_consent_version": 3}])
        adapter = adapter_cls.return_value
        adapter.ready = True
        adapter.search.return_value = [
            self.valid_memory,
            {"memory": "Old consent generation", "metadata": {
                "source": "pwa_studio_manual_note", "category": "project", "consent_version": 2
            }},
            {"memory": "Untrusted unrelated record", "metadata": {
                "source": "other", "category": "other", "consent_version": 3
            }},
        ]
        result = retrieve_assistant_memory_context(self.settings, self.user_id, "kati", "character design")
        self.assertEqual(result, [{"category": "project", "content": "Keep the character's red hair"}])
        self.assertEqual(adapter.search.call_args.kwargs["consent_version"], 3)
        self.assertEqual(adapter.search.call_args.args[:3], (self.user_id, "kati", "character design"))
        self.assertEqual(get.call_count, 2)  # before request and after response

    @patch("app.services.assistant_memory_retrieval.Mem0OssAdapter")
    @patch("app.services.assistant_memory_retrieval.httpx.get")
    def test_disabled_consent_never_queries_mem0(self, get, adapter_cls):
        get.return_value = FakeResponse([{"enabled": False, "mem0_consent_version": 4}])
        self.assertEqual(
            retrieve_assistant_memory_context(self.settings, self.user_id, "pixel", "repo"),
            [],
        )
        adapter_cls.assert_not_called()

    @patch("app.services.assistant_memory_retrieval.list_enabled_memory_notes")
    @patch("app.services.assistant_memory_retrieval.Mem0OssAdapter")
    @patch("app.services.assistant_memory_retrieval.httpx.get")
    def test_mem0_outage_falls_back_only_after_rechecking_active_consent(self, get, adapter_cls, fallback):
        get.side_effect = [
            FakeResponse([{"enabled": True, "mem0_consent_version": 1}]),
            FakeResponse([{"enabled": True, "mem0_consent_version": 1}]),
            FakeResponse([{"enabled": True, "mem0_consent_version": 1}]),
        ]
        adapter = adapter_cls.return_value
        adapter.ready = True
        adapter.search.side_effect = httpx.ConnectError("network unavailable")
        fallback.return_value = [{"category": "workflow", "content": "Use draft PRs"}]
        self.assertEqual(
            retrieve_assistant_memory_context(self.settings, self.user_id, "pixel", "workflow"),
            [{"category": "workflow", "content": "Use draft PRs"}],
        )
        fallback.assert_called_once()

    @patch("app.services.assistant_memory_retrieval.list_enabled_memory_notes")
    @patch("app.services.assistant_memory_retrieval.Mem0OssAdapter")
    @patch("app.services.assistant_memory_retrieval.httpx.get")
    def test_concurrent_opt_out_before_request_does_not_fall_back(self, get, adapter_cls, fallback):
        get.side_effect = [
            FakeResponse([{"enabled": True, "mem0_consent_version": 1}]),
            FakeResponse([{"enabled": False, "mem0_consent_version": 2}]),
        ]
        adapter = adapter_cls.return_value
        adapter.ready = True

        def search(*args, **kwargs):
            kwargs["before_request"]()
            return []

        adapter.search.side_effect = search
        self.assertEqual(
            retrieve_assistant_memory_context(self.settings, self.user_id, "finance_auditor", "report"),
            [],
        )
        fallback.assert_not_called()

    @patch("app.services.assistant_memory_retrieval.list_enabled_memory_notes")
    @patch("app.services.assistant_memory_retrieval.Mem0OssAdapter")
    @patch("app.services.assistant_memory_retrieval.httpx.get")
    def test_opt_out_during_mem0_search_discards_returned_memory(self, get, adapter_cls, fallback):
        get.side_effect = [
            FakeResponse([{"enabled": True, "mem0_consent_version": 7}]),
            FakeResponse([{"enabled": True, "mem0_consent_version": 7}]),
            FakeResponse([{"enabled": False, "mem0_consent_version": 8}]),
        ]
        adapter = adapter_cls.return_value
        adapter.ready = True

        def search(*args, **kwargs):
            kwargs["before_request"]()
            return [self.valid_memory]

        adapter.search.side_effect = search
        self.assertEqual(
            retrieve_assistant_memory_context(self.settings, self.user_id, "kati", "design"),
            [],
        )
        fallback.assert_not_called()

    @patch("app.services.assistant_memory_retrieval.list_enabled_memory_notes")
    @patch("app.services.assistant_memory_retrieval.Mem0OssAdapter")
    @patch("app.services.assistant_memory_retrieval.httpx.get")
    def test_opt_out_during_mem0_outage_blocks_canonical_fallback(self, get, adapter_cls, fallback):
        get.side_effect = [
            FakeResponse([{"enabled": True, "mem0_consent_version": 2}]),
            FakeResponse([{"enabled": True, "mem0_consent_version": 2}]),
            FakeResponse([{"enabled": False, "mem0_consent_version": 3}]),
        ]
        adapter = adapter_cls.return_value
        adapter.ready = True

        def search(*args, **kwargs):
            kwargs["before_request"]()
            raise httpx.ConnectError("network unavailable")

        adapter.search.side_effect = search
        self.assertEqual(
            retrieve_assistant_memory_context(self.settings, self.user_id, "pixel", "workflow"),
            [],
        )
        fallback.assert_not_called()


if __name__ == "__main__":
    unittest.main()
