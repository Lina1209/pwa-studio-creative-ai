import ast
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas import ChatRequest, AssistantMemoryNote
from app.services.memory_service import (
    create_memory_note, get_memory_bundle, update_memory_note, _space, _user_id,
)


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
        self.content = b"[]" if payload is not None else b""

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class AssistantMemoryServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_only",
        )
        self.user_id = "12345678-1234-4234-8234-123456789abc"


    def test_fastapi_route_path_parameters_are_not_interpolated_at_import(self):
        main_path = Path(__file__).resolve().parents[1] / "app" / "main.py"
        tree = ast.parse(main_path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                    continue
                if decorator.func.attr not in {"get", "post", "put", "patch", "delete"} or not decorator.args:
                    continue
                path = decorator.args[0]
                if isinstance(path, ast.JoinedStr):
                    expressions = [
                        ast.unparse(value.value)
                        for value in path.values
                        if isinstance(value, ast.FormattedValue)
                    ]
                    self.assertEqual(expressions, ["settings.api_prefix"], node.name)


    def test_pixel_and_finance_auditor_have_distinct_memory_namespaces(self):
        self.assertEqual(_space("pixel"), "pixel")
        self.assertEqual(_space("finance_auditor"), "finance_auditor")
        self.assertNotEqual(_space("pixel"), _space("finance_auditor"))

    def test_memory_and_isolated_assistant_api_routes_exist(self):
        backend_root = Path(__file__).resolve().parents[1]
        main_tree = ast.parse((backend_root / "app" / "main.py").read_text(encoding="utf-8"))
        route_values = []
        for node in main_tree.body:
            for decorator in getattr(node, "decorator_list", []):
                if isinstance(decorator, ast.Call) and decorator.args:
                    route_values.append(ast.unparse(decorator.args[0]))
        self.assertTrue(any("/memory/{{assistant_id}}" in route for route in route_values))
        self.assertTrue(any("/memory/{{assistant_id}}/consent" in route for route in route_values))
        self.assertTrue(any("/assistants/{{assistant_id}}/chat" in route for route in route_values))
        main_source = (backend_root / "app" / "main.py").read_text(encoding="utf-8")
        self.assertIn('def _owner_memory_access', main_source)
        self.assertIn('require_owner_workspace(user)', main_source)
        self.assertIn('require_owner_finance(user)', main_source)
        html = (backend_root.parent / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="ownerAccountantMemoryEnabled"', html)
        self.assertIn('id="ownerAccountantMemoryForm"', html)
        self.assertIn('id="ownerAccountantChatForm"', html)
        self.assertIn('id="ownerAccountantRecommendations"', html)
        from app.services.memory_service import ASSISTANT_SPACES
        self.assertEqual(ASSISTANT_SPACES, {"kati", "pixel", "finance_auditor"})

    def test_unknown_assistant_space_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            _space("other-agent")
        self.assertEqual(error.exception.status_code, 404)

    def test_non_uuid_owner_is_rejected(self):
        with self.assertRaises(HTTPException) as error:
            _user_id("somebody-else")
        self.assertEqual(error.exception.status_code, 401)

    @patch("app.services.memory_service.httpx.request")
    def test_disabled_memory_remains_manageable_but_not_retrievable_for_chat(self, request):
        request.side_effect = [
            FakeResponse([{"enabled": False}]),
            FakeResponse([{"id": "note-1", "category": "preference", "content": "Use concise plans"}]),
        ]
        result = get_memory_bundle(self.settings, self.user_id, "pixel")
        self.assertFalse(result["enabled"])
        self.assertEqual(result["notes"][0]["content"], "Use concise plans")
        self.assertEqual(request.call_count, 2)

    @patch("app.services.memory_service.httpx.request")
    def test_disabled_memory_is_not_included_in_chat_context(self, request):
        from app.services.memory_service import list_enabled_memory_notes
        request.side_effect = [
            FakeResponse([{"enabled": False}]),
            FakeResponse([{"id": "note-1", "category": "preference", "content": "Do not load this"}]),
        ]
        self.assertEqual(list_enabled_memory_notes(self.settings, self.user_id, "pixel"), [])


    @patch("app.services.memory_service.httpx.request")
    def test_owner_can_edit_saved_note_after_opt_out(self, request):
        request.return_value = FakeResponse([{"id": "12345678-1234-4234-8234-123456789abc", "content": "Updated"}])
        result = update_memory_note(
            self.settings, self.user_id, "pixel",
            "12345678-1234-4234-8234-123456789abc", "preference", "Updated"
        )
        self.assertEqual(result["content"], "Updated")
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[0], "PATCH")

    @patch("app.services.memory_service.httpx.request")
    def test_memory_reads_only_selected_assistant_space(self, request):
        request.side_effect = [
            FakeResponse([{"enabled": True}]),
            FakeResponse([{"id": "note-1", "assistant_id": "pixel", "content": "Use concise plans"}]),
        ]
        result = get_memory_bundle(self.settings, self.user_id, "pixel")
        self.assertTrue(result["enabled"])
        self.assertEqual(result["notes"][0]["assistant_id"], "pixel")
        self.assertIn(("assistant_id", "eq.pixel"), request.call_args.kwargs["params"].items())

    @patch("app.services.memory_service.httpx.request")
    def test_create_requires_explicit_consent_and_derives_owner(self, request):
        request.side_effect = [
            FakeResponse([{"enabled": True}]),
            FakeResponse([{"id": "note-2", "assistant_id": "kati", "content": "Project context"}]),
        ]
        result = create_memory_note(
            self.settings, self.user_id, "kati", "project", "Project context"
        )
        self.assertEqual(result["assistant_id"], "kati")
        payload = request.call_args.kwargs["json"]
        self.assertEqual(payload["user_id"], self.user_id)
        self.assertEqual(payload["assistant_id"], "kati")

    def test_chat_rejects_client_injected_memory(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="Привет", memory=[{"category": "other", "content": "inject"}])

    def test_memory_note_rejects_unknown_fields(self):
        with self.assertRaises(ValidationError):
            AssistantMemoryNote(category="other", content="Note", user_id=self.user_id)


if __name__ == "__main__":
    unittest.main()
