import unittest
from pydantic import ValidationError

from app.services.pixel_workspace_context import PixelWorkspaceContext, build_pixel_workspace_context


class PixelWorkspaceContextTests(unittest.TestCase):
    def test_pixel_context_maps_active_workspace_to_fixed_capabilities(self):
        result = build_pixel_workspace_context(PixelWorkspaceContext(workspace_id="editor", action="check"))
        self.assertEqual(result["workspace_title"], "Видеоредактор")
        self.assertIn("проверить настройки экспорта", result["available_guidance"])
        self.assertEqual(result["requested_action"], "check")

    def test_pixel_context_never_grants_execution_or_data_access(self):
        result = build_pixel_workspace_context(
            PixelWorkspaceContext(workspace_id="library", user_goal="Организуй мои файлы")
        )
        self.assertFalse(result["execution_enabled"])
        self.assertFalse(result["file_access_enabled"])
        self.assertFalse(result["database_write_enabled"])
        self.assertFalse(result["external_calls_enabled"])
        self.assertTrue(result["user_goal_is_untrusted"])

    def test_each_pixel_action_has_bounded_non_executing_guidance(self):
        expected = {
            "explain": "пошаговое объяснение",
            "create": "черновик или план",
            "edit": "конкретную редакцию",
            "check": "подтверждённые ошибки",
            "organize": "структуру, категории",
        }
        for action, phrase in expected.items():
            with self.subTest(action=action):
                result = build_pixel_workspace_context(
                    PixelWorkspaceContext(workspace_id="editor", action=action)
                )
                self.assertIn(phrase, result["action_guidance"])
                self.assertFalse(result["execution_enabled"])
                self.assertFalse(result["file_access_enabled"])
                self.assertFalse(result["database_write_enabled"])
                self.assertFalse(result["external_calls_enabled"])

    def test_pixel_catalog_covers_about_and_guestspace(self):
        for workspace_id, expected_title in (("about", "О студии"), ("guestspace", "Гостевое пространство")):
            with self.subTest(workspace_id=workspace_id):
                result = build_pixel_workspace_context(PixelWorkspaceContext(workspace_id=workspace_id))
                self.assertEqual(result["workspace_title"], expected_title)
                self.assertFalse(result["execution_enabled"])

    def test_pixel_context_rejects_unknown_workspace_and_action(self):
        with self.assertRaises(ValidationError):
            PixelWorkspaceContext(workspace_id="admin")
        with self.assertRaises(ValidationError):
            PixelWorkspaceContext(workspace_id="editor", action="deploy")

    def test_pixel_context_bounds_user_goal(self):
        with self.assertRaises(ValidationError):
            PixelWorkspaceContext(workspace_id="create", user_goal="x" * 1001)


if __name__ == "__main__":
    unittest.main()
