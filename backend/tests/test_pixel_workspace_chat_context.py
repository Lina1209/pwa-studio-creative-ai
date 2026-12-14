import pytest
from pydantic import ValidationError

from app.schemas import ChatRequest


def test_chat_request_accepts_bounded_pixel_workspace_context():
    request = ChatRequest(
        message="Помоги с монтажом",
        workspace_context={"workspace_id": "editor", "action": "check"},
    )
    assert request.workspace_context.workspace_id == "editor"
    assert request.workspace_context.action == "check"


def test_chat_request_rejects_unknown_workspace_and_action():
    with pytest.raises(ValidationError):
        ChatRequest(message="Привет", workspace_context={"workspace_id": "admin"})
    with pytest.raises(ValidationError):
        ChatRequest(message="Привет", workspace_context={"workspace_id": "editor", "action": "deploy"})


def test_chat_request_limits_untrusted_workspace_goal():
    with pytest.raises(ValidationError):
        ChatRequest(
            message="Привет",
            workspace_context={"workspace_id": "library", "user_goal": "x" * 1001},
        )
