import unittest
from types import SimpleNamespace
from fastapi import HTTPException

from app.services.writers_room_service import build_writers_room_messages


def payload(**overrides):
    base = {
        "brief": "Героиня ищет исчезнувший город и сталкивается с выбором.",
        "bible": SimpleNamespace(
            logline="Путешествие к городу", world="Фантастический мир",
            rules="Магия имеет цену", visual_style="Кинематографичный реализм",
            story_arcs="Героиня учится доверять",
        ),
        "characters": [{"name": "Алиса", "appearanceLock": "Рыжие волосы"}],
        "scenes": [{"title": "Порог", "continuity": "Карта в левой руке"}],
        "format": "film", "episode_count": 1, "target_minutes": 12,
        "language": "Russian",
    }
    base.update(overrides)
    return SimpleNamespace(**base)


class WritersRoomServiceTests(unittest.TestCase):
    def test_prompt_includes_canon_characters_and_scene_continuity(self):
        messages = build_writers_room_messages(payload())
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("сохраняй канон", messages[0]["content"].lower())
        self.assertIn("Магия имеет цену", messages[1]["content"])
        self.assertIn("Алиса", messages[1]["content"])
        self.assertIn("Карта в левой руке", messages[1]["content"])
        self.assertIn("Russian", messages[1]["content"])

    def test_context_size_is_bounded(self):
        with self.assertRaises(HTTPException) as caught:
            build_writers_room_messages(payload(brief="x" * 8000,
                characters=[{"notes": "x" * 3000} for _ in range(20)],
                scenes=[{"action": "x" * 3000} for _ in range(40)]))
        self.assertEqual(caught.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
