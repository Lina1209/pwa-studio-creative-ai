import unittest

from app.services.context_service import select_recent_chat_history


class SelectRecentChatHistoryTests(unittest.TestCase):
    def test_keeps_latest_messages_in_original_order(self):
        history = [
            {"role": "user", "content": "one"},
            {"role": "assistant", "content": "two"},
            {"role": "user", "content": "three"},
        ]
        self.assertEqual(select_recent_chat_history(history), history)

    def test_enforces_aggregate_character_budget_without_truncating_messages(self):
        history = [
            {"role": "user", "content": "old"},
            {"role": "assistant", "content": "12345"},
            {"role": "user", "content": "67890"},
        ]
        self.assertEqual(
            select_recent_chat_history(history, max_chars=10),
            history[1:],
        )

    def test_stops_at_newest_message_that_does_not_fit(self):
        history = [
            {"role": "user", "content": "old context"},
            {"role": "assistant", "content": "recent answer"},
        ]
        self.assertEqual(
            select_recent_chat_history(history, max_chars=5),
            [],
        )

    def test_enforces_turn_limit_from_newest_end(self):
        history = [{"role": "user", "content": str(index)} for index in range(15)]
        self.assertEqual(
            select_recent_chat_history(history, max_turns=3),
            history[-3:],
        )

    def test_empty_or_non_positive_budget_returns_empty(self):
        history = [{"role": "user", "content": "hello"}]
        self.assertEqual(select_recent_chat_history([],), [])
        self.assertEqual(select_recent_chat_history(history, max_turns=0), [])
        self.assertEqual(select_recent_chat_history(history, max_chars=0), [])

    def test_does_not_mutate_input(self):
        history = [{"role": "user", "content": "hello"}]
        original = [dict(turn) for turn in history]
        select_recent_chat_history(history)
        self.assertEqual(history, original)


if __name__ == "__main__":
    unittest.main()
