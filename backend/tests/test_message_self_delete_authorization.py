import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.messaging_service import delete_message_for_self


class DeleteMessageAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(app_env="test")
        self.user_id = "00000000-0000-0000-0000-000000000001"
        self.message_id = "10000000-0000-0000-0000-000000000001"

    @patch("app.services.messaging_service._request")
    def test_write_rechecks_participant_ownership(self, request):
        request.side_effect = [
            [{"id": self.message_id, "sender_id": self.user_id,
              "recipient_id": "00000000-0000-0000-0000-000000000002"}],
            [{"id": self.message_id}],
        ]

        result = delete_message_for_self(self.settings, self.user_id, self.message_id)

        self.assertEqual(result, {"deleted_for_you": True})
        update_call = request.call_args_list[1]
        self.assertEqual(update_call.args[1:3], ("PATCH", "direct_messages"))
        self.assertEqual(
            update_call.kwargs["params"]["or"],
            f"(sender_id.eq.{self.user_id},recipient_id.eq.{self.user_id})",
        )
        self.assertIn("deleted_for_sender_at", update_call.kwargs["payload"])

    @patch("app.services.messaging_service._request")
    def test_update_without_matching_participant_returns_not_found(self, request):
        request.side_effect = [
            [{"id": self.message_id, "sender_id": self.user_id,
              "recipient_id": "10000000-0000-0000-0000-000000000002"}],
            [],
        ]

        with self.assertRaises(HTTPException) as raised:
            delete_message_for_self(self.settings, self.user_id, self.message_id)

        self.assertEqual(raised.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
