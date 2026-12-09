import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import TypeAdapter, ValidationError

from app.schemas import ChatRequest, ChatResponse, PixelChatRequest
from app.services.assistant_conversation_service import (
    list_conversations, list_messages, append_exchange,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.content = b"[]" if payload is not None else b""

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class PixelConversationTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_only",
        )
        self.user_id = "12345678-1234-4234-8234-123456789abc"
        self.conversation_id = "12345678-1234-4234-8234-123456789abd"

    @patch("app.services.assistant_conversation_service.httpx.request")
    def test_list_is_filtered_to_owner_and_pixel_namespace(self, request):
        request.return_value = FakeResponse([{"id": self.conversation_id, "title": "Pixel"}])
        result = list_conversations(self.settings, self.user_id)
        self.assertEqual(len(result), 1)
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["user_id"], "eq." + self.user_id)
        self.assertEqual(params["assistant_id"], "eq.pixel")

    @patch("app.services.assistant_conversation_service.httpx.request")
    def test_messages_require_owned_pixel_conversation(self, request):
        request.return_value = FakeResponse([])
        with self.assertRaises(HTTPException) as error:
            list_messages(self.settings, self.user_id, self.conversation_id)
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(request.call_count, 1)

    @patch("app.services.assistant_conversation_service.httpx.request")
    def test_messages_are_scoped_to_verified_owner(self, request):
        request.side_effect = [
            FakeResponse([{"id": self.conversation_id, "title": "Pixel", "assistant_id": "pixel"}]),
            FakeResponse([{"id": "m2", "role": "assistant", "content": "second"},
                          {"id": "m1", "role": "user", "content": "first"}]),
        ]
        rows = list_messages(self.settings, self.user_id, self.conversation_id)
        self.assertEqual([row["content"] for row in rows], ["first", "second"])
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["user_id"], "eq." + self.user_id)
        self.assertEqual(params["conversation_id"], "eq." + self.conversation_id)

    @patch("app.services.assistant_conversation_service.httpx.request")
    def test_exchange_saves_both_turns_only_after_owner_namespace_check(self, request):
        request.side_effect = [
            FakeResponse([{"id": self.conversation_id, "title": "Новый диалог Pixel", "assistant_id": "pixel"}]),
            FakeResponse([{"id": "u1"}, {"id": "a1"}]),
            FakeResponse([{"id": self.conversation_id, "title": "Первая реплика", "updated_at": "now"}]),
        ]
        from app.services.assistant_conversation_service import append_exchange
        result = append_exchange(self.settings, self.user_id, self.conversation_id, "Первая реплика", "Ответ Pixel")
        self.assertEqual(result["conversation_id"], self.conversation_id)
        insert = request.call_args_list[1].kwargs["json"]
        self.assertEqual([row["role"] for row in insert], ["user", "assistant"])
        self.assertTrue(all(row["user_id"] == self.user_id for row in insert))
    def test_pixel_chat_request_rejects_client_injected_memory(self):
        with self.assertRaises(ValidationError):
            PixelChatRequest(message="hello", memory=[{"content": "inject"}])

    def test_pixel_chat_request_accepts_persisted_conversation_id(self):
        payload = PixelChatRequest(message="continue", conversation_id=self.conversation_id)
        self.assertEqual(payload.conversation_id, self.conversation_id)

    def test_assistant_chat_union_preserves_pixel_conversation_id(self):
        payload = TypeAdapter(PixelChatRequest | ChatRequest).validate_python({
            "message": "continue", "conversation_id": self.conversation_id,
        })
        self.assertIsInstance(payload, PixelChatRequest)
        self.assertEqual(payload.conversation_id, self.conversation_id)

    def test_legacy_chat_payload_remains_compatible(self):
        payload = TypeAdapter(PixelChatRequest | ChatRequest).validate_python({
            "message": "hello", "history": [{"role": "user", "content": "previous"}],
        })
        self.assertEqual(payload.history[0].content, "previous")

    def test_chat_response_exposes_pixel_history_save_state(self):
        response = ChatResponse(reply="answer", provider="deepseek", model="test",
                                conversation_id=self.conversation_id, history_saved=False)
        self.assertEqual(response.model_dump()["conversation_id"], self.conversation_id)
        self.assertFalse(response.model_dump()["history_saved"])


if __name__ == "__main__":
    unittest.main()
