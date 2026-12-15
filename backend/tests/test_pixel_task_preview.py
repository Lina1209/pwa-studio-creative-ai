import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError

from app import main as api_main
from app.core.config import Settings
from app.schemas import PixelPreviewRequest
from app.services.auth import StudioUser
from app.services.pixel_workspace_context import (
    PixelWorkspaceContext,
    build_pixel_task_preview,
)


class PixelTaskPreviewTests(unittest.TestCase):
    def test_preview_contains_steps_for_every_allowlisted_action(self):
        for action in ("explain", "create", "edit", "check", "organize"):
            with self.subTest(action=action):
                result = build_pixel_task_preview(
                    PixelWorkspaceContext(
                        workspace_id="editor",
                        action=action,
                        user_goal="Подготовить безопасный план",
                    )
                )
                self.assertEqual(result["mode"], "preview_only")
                self.assertEqual(result["action"], action)
                self.assertEqual(len(result["suggested_steps"]), 3)
                self.assertTrue(result["requires_user_confirmation"])
                self.assertFalse(result["execution_available"])
                self.assertFalse(result["side_effects"])
                self.assertFalse(result["file_access_enabled"])
                self.assertFalse(result["database_write_enabled"])
                self.assertFalse(result["external_calls_enabled"])
                self.assertTrue(result["user_goal_is_untrusted"])

    def test_preview_does_not_require_user_goal(self):
        result = build_pixel_task_preview(
            PixelWorkspaceContext(workspace_id="home", action="explain")
        )
        self.assertTrue(result["objective"])
        self.assertEqual(result["workspace_title"], "Главная")

    def test_preview_request_rejects_unknown_actions_and_oversized_goal(self):
        with self.assertRaises(ValidationError):
            PixelPreviewRequest(workspace_id="editor", action="deploy")
        with self.assertRaises(ValidationError):
            PixelPreviewRequest(workspace_id="editor", user_goal="x" * 1001)

    def test_api_is_disabled_by_default(self):
        original = api_main.settings
        api_main.settings = Settings(pixel_preview_enabled=False)
        try:
            with self.assertRaises(HTTPException) as caught:
                api_main.preview_pixel_task(
                    PixelPreviewRequest(workspace_id="editor", action="check"),
                    StudioUser(
                        user_id="11111111-1111-4111-8111-111111111111",
                        email=None,
                        role="creator",
                    ),
                )
            self.assertEqual(caught.exception.status_code, 404)
        finally:
            api_main.settings = original

    def test_enabled_api_checks_suspension_and_user_goal_then_returns_preview(self):
        original = api_main.settings
        api_main.settings = Settings(pixel_preview_enabled=True)
        try:
            payload = PixelPreviewRequest(
                workspace_id="editor",
                action="edit",
                user_goal="Предложить улучшение таймлайна",
            )
            user = StudioUser(
                user_id="11111111-1111-4111-8111-111111111111",
                email=None,
                role="creator",
            )
            with patch("app.main.ensure_user_not_suspended") as suspension_check, patch("app.main.check_content") as content_check:
                result = api_main.preview_pixel_task(payload, user)
            suspension_check.assert_called_once_with(
                api_main.settings, user.user_id, "assistant"
            )
            content_check.assert_called_once_with(payload.user_goal)
            self.assertEqual(result["mode"], "preview_only")
            self.assertEqual(result["action"], "edit")
            self.assertFalse(result["execution_available"])
            self.assertFalse(result["side_effects"])
        finally:
            api_main.settings = original


    def test_enabled_api_rejects_suspended_user_before_content_check(self):
        original = api_main.settings
        api_main.settings = Settings(pixel_preview_enabled=True)
        try:
            payload = PixelPreviewRequest(
                workspace_id="editor",
                action="check",
                user_goal="Проверить проект",
            )
            user = StudioUser(
                user_id="11111111-1111-4111-8111-111111111111",
                email=None,
                role="creator",
            )
            with patch(
                "app.main.ensure_user_not_suspended",
                side_effect=HTTPException(status_code=403, detail="Suspended"),
            ) as suspension_check, patch("app.main.check_content") as content_check:
                with self.assertRaises(HTTPException) as caught:
                    api_main.preview_pixel_task(payload, user)
            self.assertEqual(caught.exception.status_code, 403)
            suspension_check.assert_called_once()
            content_check.assert_not_called()
        finally:
            api_main.settings = original

    def test_enabled_api_stops_when_content_safety_rejects_goal(self):
        original = api_main.settings
        api_main.settings = Settings(pixel_preview_enabled=True)
        try:
            payload = PixelPreviewRequest(
                workspace_id="editor",
                action="create",
                user_goal="Небезопасный запрос",
            )
            user = StudioUser(
                user_id="11111111-1111-4111-8111-111111111111",
                email=None,
                role="creator",
            )
            with patch("app.main.ensure_user_not_suspended"), patch(
                "app.main.check_content",
                side_effect=HTTPException(status_code=400, detail="Rejected"),
            ) as content_check:
                with self.assertRaises(HTTPException) as caught:
                    api_main.preview_pixel_task(payload, user)
            self.assertEqual(caught.exception.status_code, 400)
            content_check.assert_called_once_with(payload.user_goal)
        finally:
            api_main.settings = original


if __name__ == "__main__":
    unittest.main()
