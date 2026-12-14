import unittest
from pydantic import ValidationError

from app.schemas import ChatRequest


class PixelWorkspaceChatContextTests(unittest.TestCase):
    def test_chat_request_accepts_bounded_pixel_workspace_context(self):
        request = ChatRequest(
            message="Помоги с монтажом",
            workspace_context={"workspace_id": "editor", "action": "check"},
        )
        self.assertEqual(request.workspace_context.workspace_id, "editor")
        self.assertEqual(request.workspace_context.action, "check")

    def test_chat_request_rejects_unknown_workspace_and_action(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message="Привет", workspace_context={"workspace_id": "admin"})
        with self.assertRaises(ValidationError):
            ChatRequest(message="Привет", workspace_context={"workspace_id": "editor", "action": "deploy"})

    def test_chat_request_limits_untrusted_workspace_goal(self):
        with self.assertRaises(ValidationError):
            ChatRequest(
                message="Привет",
                workspace_context={"workspace_id": "library", "user_goal": "x" * 1001},
            )


if __name__ == "__main__":
    unittest.main()
