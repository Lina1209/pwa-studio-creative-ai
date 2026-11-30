import unittest

from pydantic import ValidationError

from app.core.config import Settings
from app.schemas import (
    ChatRequest,
    ChatTurn,
    ProfileUpdateRequest,
    PromptRequest,
    ReportCreateRequest,
)
from app.services.auth import StudioUser, require_admin


class ExistingApiContractTests(unittest.TestCase):
    def test_chat_request_accepts_valid_message_and_history(self):
        request = ChatRequest(
            message="Помоги придумать сцену",
            history=[ChatTurn(role="user", content="Начнём")],
        )
        self.assertEqual(request.message, "Помоги придумать сцену")
        self.assertEqual(len(request.history), 1)

    def test_chat_request_rejects_empty_message(self):
        with self.assertRaises(ValidationError):
            ChatRequest(message=" ")

    def test_chat_request_rejects_more_than_twenty_history_turns(self):
        turns = [ChatTurn(role="user", content=f"turn {index}") for index in range(21)]
        with self.assertRaises(ValidationError):
            ChatRequest(message="Продолжим", history=turns)

    def test_chat_turn_rejects_unknown_role(self):
        with self.assertRaises(ValidationError):
            ChatTurn(role="system", content="not allowed")

    def test_prompt_request_enforces_field_limits(self):
        with self.assertRaises(ValidationError):
            PromptRequest(idea="x" * 8001)

    def test_report_category_is_allowlisted(self):
        with self.assertRaises(ValidationError):
            ReportCreateRequest(category="anything", description="A sufficiently long report")

    def test_profile_username_is_constrained(self):
        with self.assertRaises(ValidationError):
            ProfileUpdateRequest(username="name with spaces")

    def test_allowed_origins_are_normalized(self):
        settings = Settings(cors_origins=" https://example.com/ ,http://localhost:5500 ")
        self.assertEqual(
            settings.allowed_origins,
            ["https://example.com", "http://localhost:5500"],
        )

    def test_non_admin_cannot_pass_admin_guard(self):
        creator = StudioUser(
            user_id="00000000-0000-0000-0000-000000000001",
            email="creator@example.test",
            role="creator",
        )
        with self.assertRaises(Exception) as raised:
            require_admin(creator)
        self.assertEqual(getattr(raised.exception, "status_code", None), 403)

    def test_admin_passes_admin_guard(self):
        owner = StudioUser(
            user_id="00000000-0000-0000-0000-000000000002",
            email="owner@example.test",
            role="admin",
        )
        self.assertIs(require_admin(owner), owner)


if __name__ == "__main__":
    unittest.main()
