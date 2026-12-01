import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import ValidationError

from app.schemas import ChatRequest


class KatiMemorySchemaTests(unittest.TestCase):
    def test_memory_is_optional_and_defaults_empty(self):
        payload = ChatRequest(message="Привет")
        self.assertEqual(payload.memory, [])

    def test_accepts_valid_memory_notes(self):
        payload = ChatRequest(message="Привет", memory=[
            {"category": "project", "content": "Разрабатываем PWA Studio."},
            {"category": "workflow", "content": "Нужны короткие инструкции."},
        ])
        self.assertEqual(len(payload.memory), 2)

    def test_rejects_more_than_thirty_notes(self):
        notes = [{"category": "other", "content": "Заметка"} for _ in range(31)]
        with self.assertRaises(ValidationError):
            ChatRequest(message="Привет", memory=notes)

    def test_rejects_note_over_three_hundred_characters(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="Привет", memory=[
                {"category": "other", "content": "x" * 301}
            ])

    def test_rejects_aggregate_memory_over_six_thousand_characters(self):
        notes = [
            {"category": "other", "content": "x" * 300}
            for _ in range(20)
        ] + [{"category": "other", "content": "x"}]
        with self.assertRaises(ValidationError):
            ChatRequest(message="Привет", memory=notes)

    def test_rejects_unexpected_note_fields(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="Привет", memory=[
                {"category": "other", "content": "Заметка", "user_id": "another-user"}
            ])

    def test_rejects_unknown_category(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="Привет", memory=[
                {"category": "secret", "content": "Неизвестная категория"}
            ])


if __name__ == "__main__":
    unittest.main()
