import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main
from app.core.config import Settings
from app.services.auth import StudioUser, get_current_user

USER_ID = "123e4567-e89b-12d3-a456-426614174000"


class AIGenerationApiContractTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        main.app.dependency_overrides[get_current_user] = lambda: StudioUser(
            user_id=USER_ID, email="creator@example.invalid", role="creator"
        )
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_prompt_studio_calls_authenticated_ai_route_and_returns_provider_metadata(self):
        settings = Settings(app_env="test", ai_provider="deepseek", ai_model="deepseek-chat")
        ai_result = SimpleNamespace(text="Кинематографичный промт готов.", actual_model="deepseek/test-model")
        with patch.object(main, "settings", settings), \
             patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation") as paid_gate, \
             patch.object(main, "ask_ai", return_value=ai_result) as ask, \
             patch.object(main, "record_ai_usage") as usage:
            response = self.client.post("/api/prompts", json={
                "idea": "Древний город после дождя на закате",
                "purpose": "Генерация изображения",
                "language": "Русский",
                "style": "Кинематографичный реализм",
            })

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {
            "prompt": "Кинематографичный промт готов.",
            "provider": "deepseek",
            "model": "deepseek/test-model",
        })
        paid_gate.assert_called_once_with(settings, "deepseek")
        ask.assert_called_once()
        self.assertEqual(ask.call_args.args[2], USER_ID)
        self.assertIn("Древний город после дождя на закате", ask.call_args.args[1][1]["content"])
        usage.assert_called_once()
        self.assertEqual(usage.call_args.kwargs["endpoint"], "prompts")

    def test_writers_room_calls_authenticated_ai_route_with_project_canon(self):
        settings = Settings(app_env="test", ai_provider="deepseek", ai_model="deepseek-chat")
        ai_result = SimpleNamespace(text="Сцена 1: героиня находит карту.", actual_model="deepseek/test-model")
        with patch.object(main, "settings", settings), \
             patch.object(main, "ensure_user_not_suspended"), \
             patch.object(main, "require_paid_operation") as paid_gate, \
             patch.object(main, "ask_ai", return_value=ai_result) as ask, \
             patch.object(main, "record_ai_usage") as usage:
            response = self.client.post("/api/showfactory/writers-room", json={
                "brief": "Героиня ищет источник загадочного сигнала в старом городе.",
                "bible": {
                    "logline": "История о смелости и доверии.",
                    "world": "Город на берегу северного моря.",
                    "rules": "Сигнал слышит только главная героиня.",
                    "visual_style": "Мягкий кинематографичный свет.",
                    "story_arcs": "От страха к сотрудничеству.",
                },
                "characters": [{"name": "Алиса", "role": "Главная героиня"}],
                "scenes": [{"title": "Старый маяк", "camera": "Общий план"}],
                "format": "film",
                "episode_count": 1,
                "target_minutes": 5,
                "language": "Русский",
            })

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {
            "draft": "Сцена 1: героиня находит карту.",
            "provider": "deepseek",
            "model": "deepseek/test-model",
        })
        paid_gate.assert_called_once_with(settings, "deepseek")
        ask.assert_called_once()
        messages = ask.call_args.args[1]
        self.assertTrue(any("Алиса" in message["content"] for message in messages))
        self.assertEqual(ask.call_args.args[2], USER_ID)
        usage.assert_called_once()
        self.assertEqual(usage.call_args.kwargs["endpoint"], "showfactory_writers_room")

    def test_invalid_prompt_and_short_writers_room_brief_never_call_provider(self):
        with patch.object(main, "ask_ai") as ask:
            prompt = self.client.post("/api/prompts", json={"idea": ""})
            writers_room = self.client.post("/api/showfactory/writers-room", json={"brief": "коротко"})

        self.assertEqual(prompt.status_code, 422)
        self.assertEqual(writers_room.status_code, 422)
        ask.assert_not_called()


if __name__ == "__main__":
    unittest.main()
