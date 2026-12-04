import unittest
from unittest.mock import Mock

from app.services.generation_service import _is_quote_replay_conflict


class GenerationQuoteReplayConflictTests(unittest.TestCase):
    def test_recognizes_unique_quote_id_violation(self):
        response = Mock()
        response.json.return_value = {
            "code": "23505",
            "message": "duplicate key value violates unique constraint",
            "details": "Key (owner_id, (settings ->> 'quote_id')) already exists.",
        }
        self.assertTrue(_is_quote_replay_conflict(response))

    def test_does_not_classify_other_unique_violation_as_quote_replay(self):
        response = Mock()
        response.json.return_value = {
            "code": "23505",
            "message": "duplicate key value violates unique constraint",
            "details": "Key (id) already exists.",
        }
        self.assertFalse(_is_quote_replay_conflict(response))

    def test_does_not_classify_non_unique_error_as_quote_replay(self):
        response = Mock()
        response.json.return_value = {
            "code": "42501",
            "message": "permission denied",
            "details": "settings quote_id",
        }
        self.assertFalse(_is_quote_replay_conflict(response))

    def test_handles_non_json_error_response(self):
        response = Mock()
        response.json.side_effect = ValueError("not json")
        self.assertFalse(_is_quote_replay_conflict(response))


if __name__ == "__main__":
    unittest.main()
