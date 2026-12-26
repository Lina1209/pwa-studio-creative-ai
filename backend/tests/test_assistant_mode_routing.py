import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main, assistant_memory_api as api
from app.core.config import Settings
from app.services.auth import StudioUser, get_current_user

USER_ID = "123e4567-e89b-12d3-a456-426614174000"


class AssistantModeRoutingTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=USER_ID, email="user@example.invalid", role="creator"
        )
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_assistant_spaces_status_is_private_and_disabled_by_default(self):
        settings = Settings(app_env="test", assistant_spaces_enabled=False)
        with patch.object(api, "get_settings", return_value=settings):
            response = self.client.get("/api/assistant-spaces/status")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["enabled"])
        self.assertEqual(response.json()["spaces"], ["kati"])
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_assistant_spaces_status_exposes_pixel_only_after_rollout_flag(self):
        settings = Settings(app_env="test", assistant_spaces_enabled=True, pixel_assistant_enabled=True)
        with patch.object(api, "get_settings", return_value=settings):
            response = self.client.get("/api/assistant-spaces/status")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["enabled"])
        self.assertEqual(response.json()["spaces"], ["kati", "pixel"])

    def test_pixel_chat_is_server_blocked_until_assistant_spaces_rollout(self):
        settings = Settings(app_env="test", ai_provider="deepseek", assistant_spaces_enabled=False)
        with patch.object(main, "settings", settings), \
             patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation"), \
             patch.object(main, "ask_ai") as ask:
            response = self.client.post("/api/chat", json={
                "message": "Проверь задачу",
                "history": [],
                "workspace_context": {"workspace_id": "home", "action": "check"},
            })
        self.assertEqual(response.status_code, 404)
        ask.assert_not_called()

    def test_kati_and_pixel_use_distinct_prompts_and_memory_spaces(self):
        settings = Settings(
            app_env="test",
            ai_provider="deepseek",
            assistant_memory_enabled=True,
            assistant_spaces_enabled=True,
            pixel_assistant_enabled=True,
        )
        ai_result = SimpleNamespace(text="Ответ готов.", actual_model="test-model")
        with patch.object(main, "settings", settings), \
             patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation"), \
             patch.object(main, "ask_ai", return_value=ai_result) as ask, \
             patch.object(main, "record_ai_usage"), \
             patch("app.services.memory_service.list_enabled_memory_notes",
                   side_effect=[
                       [{"category": "preference", "content": "Творческий стиль"}],
                       [{"category": "workflow", "content": "Проверяй тесты"}],
                   ]) as memory:
            kati = self.client.post("/api/chat", json={"message": "Придумай идею", "history": []})
            pixel = self.client.post("/api/chat", json={
                "message": "Проверь рабочее пространство",
                "history": [],
                "workspace_context": {
                    "workspace_id": "home", "action": "check",
                    "user_goal": "Проверь рабочее пространство",
                },
            })

        self.assertEqual(kati.status_code, 200, kati.text)
        self.assertEqual(pixel.status_code, 200, pixel.text)
        self.assertEqual(memory.call_args_list[0].args, (settings, USER_ID, "kati"))
        self.assertEqual(memory.call_args_list[1].args, (settings, USER_ID, "pixel"))
        kati_system = ask.call_args_list[0].args[1][0]["content"]
        pixel_system = ask.call_args_list[1].args[1][0]["content"]
        self.assertIn("Тебя зовут Кати", kati_system)
        self.assertIn("Тебя зовут Пиксель", pixel_system)
        self.assertIn("Творческий стиль", ask.call_args_list[0].args[1][1]["content"])
        self.assertIn("Проверяй тесты", ask.call_args_list[1].args[1][1]["content"])
        self.assertNotIn("Проверяй тесты", ask.call_args_list[0].args[1][1]["content"])
        self.assertNotIn("Творческий стиль", ask.call_args_list[1].args[1][1]["content"])



    def test_katarina_chat_uses_dedicated_persona_and_memory_space(self):
        settings = Settings(app_env="test", ai_provider="deepseek", assistant_memory_enabled=True, assistant_spaces_enabled=True, katarina_assistant_enabled=True)
        ai_result = SimpleNamespace(text="Я помню наш проект.", actual_model="test-model")
        with patch.object(main, "settings", settings), patch.object(main, "ensure_user_not_suspended"), patch.object(main, "require_paid_operation"), patch.object(main, "ask_ai", return_value=ai_result) as ask, patch.object(main, "record_ai_usage"), patch("app.services.memory_service.list_enabled_memory_notes", return_value=[{"category": "project", "content": "Mirror-info — наш переводчик"}]) as memory:
            response = self.client.post("/api/chat", json={
                "message": "Что ты помнишь о нашем проекте?",
                "history": [],
                "assistant_id": "katarina",
            })

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(memory.call_args.args, (settings, USER_ID, "katarina"))
        system = ask.call_args.args[1][0]["content"]
        memory_context = ask.call_args.args[1][1]["content"]
        self.assertIn("Тебя зовут Катарина", system)
        self.assertIn("Mirror-info", memory_context)

    def test_katarina_chat_rejects_pixel_workspace_context(self):
        settings = Settings(app_env="test", ai_provider="deepseek")
        with patch.object(main, "settings", settings), patch.object(main, "ensure_user_not_suspended"), patch.object(main, "require_paid_operation"), patch.object(main, "ask_ai") as ask:
            response = self.client.post("/api/chat", json={
                "message": "Проверь",
                "assistant_id": "katarina",
                "workspace_context": {"workspace_id": "home", "action": "check"},
            })
        self.assertEqual(response.status_code, 422)
        ask.assert_not_called()


    def test_assistant_spaces_status_exposes_katarina_only_after_rollout_flags(self):
        settings = Settings(
            app_env="test",
            assistant_spaces_enabled=True,
            katarina_assistant_enabled=True,
        )
        with patch.object(api, "get_settings", return_value=settings):
            response = self.client.get("/api/assistant-spaces/status")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["spaces"], ["kati", "katarina"])
        self.assertEqual(response.json()["migration"], "0049")

    def test_pixel_stays_hidden_when_katarina_rollout_is_enabled(self):
        settings = Settings(
            app_env="test",
            assistant_spaces_enabled=True,
            pixel_assistant_enabled=False,
            katarina_assistant_enabled=True,
        )
        with patch.object(api, "get_settings", return_value=settings):
            response = self.client.get("/api/assistant-spaces/status")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["spaces"], ["kati", "katarina"])

    def test_pixel_chat_stays_blocked_when_only_katarina_is_enabled(self):
        settings = Settings(
            app_env="test",
            ai_provider="deepseek",
            assistant_spaces_enabled=True,
            pixel_assistant_enabled=False,
            katarina_assistant_enabled=True,
        )
        with (patch.object(main, "settings", settings),
              patch.object(main, "ensure_user_not_suspended"),
              patch.object(main, "require_paid_operation"),
              patch.object(main, "ask_ai") as ask):
            response = self.client.post("/api/chat", json={
                "message": "Проверь задачу",
                "history": [],
                "workspace_context": {"workspace_id": "home", "action": "check"},
            })
        self.assertEqual(response.status_code, 404)
        ask.assert_not_called()

    def test_katarina_memory_is_blocked_until_both_rollout_flags_are_enabled(self):
        settings = Settings(
            app_env="test",
            assistant_memory_enabled=True,
            assistant_spaces_enabled=True,
            katarina_assistant_enabled=False,
        )
        with patch.object(api, "get_settings", return_value=settings):
            response = self.client.get("/api/assistant-memory/katarina")
        self.assertEqual(response.status_code, 404)

    def test_katarina_memory_is_blocked_when_assistant_spaces_are_disabled(self):
        settings = Settings(
            app_env="test",
            assistant_memory_enabled=True,
            assistant_spaces_enabled=False,
            katarina_assistant_enabled=True,
        )
        with patch.object(api, "get_settings", return_value=settings):
            response = self.client.get("/api/assistant-memory/katarina")
        self.assertEqual(response.status_code, 404)

    def test_katarina_chat_is_blocked_until_rollout_flags_are_enabled(self):
        settings = Settings(app_env="test", ai_provider="deepseek")
        with patch.object(main, "settings", settings), \
             patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation"), \
             patch.object(main, "ask_ai") as ask:
            response = self.client.post("/api/chat", json={
                "message": "Привет",
                "history": [],
                "assistant_id": "katarina",
            })
        self.assertEqual(response.status_code, 404)
        ask.assert_not_called()

    def test_cloudflare_provider_override_is_scoped_to_katarina(self):
        settings = Settings(
            app_env="test",
            ai_provider="deepseek",
            katarina_ai_provider="cloudflare",
            cloudflare_workers_ai_enabled=True,
            cloudflare_workers_ai_free_tier_confirmed=True,
            cloudflare_account_id="account-id",
            cloudflare_api_token="server-token",
            assistant_spaces_enabled=True,
            katarina_assistant_enabled=True,
        )
        ai_result = SimpleNamespace(text="Ответ от отдельной модели.", actual_model="cloudflare/test")
        with patch.object(main, "settings", settings), \
             patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation") as guard, \
             patch.object(main, "ask_ai", return_value=ai_result) as ask, \
             patch.object(main, "record_ai_usage"):
            response = self.client.post("/api/chat", json={
                "message": "Привет, Катарина",
                "history": [],
                "assistant_id": "katarina",
            })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["provider"], "cloudflare")
        self.assertEqual(guard.call_args.args[1], "cloudflare")
        self.assertEqual(ask.call_args.kwargs["provider_override"], "cloudflare")

    def test_cloudflare_provider_does_not_change_kati_routing(self):
        settings = Settings(
            app_env="test",
            ai_provider="deepseek",
            katarina_ai_provider="cloudflare",
        )
        ai_result = SimpleNamespace(text="Ответ Кати.", actual_model="deepseek/test")
        with patch.object(main, "settings", settings), \
             patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation"), \
             patch.object(main, "ask_ai", return_value=ai_result) as ask, \
             patch.object(main, "record_ai_usage"):
            response = self.client.post("/api/chat", json={
                "message": "Привет, Кати",
                "history": [],
            })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["provider"], "deepseek")
        self.assertIsNone(ask.call_args.kwargs.get("provider_override"))


if __name__ == "__main__":
    unittest.main()
