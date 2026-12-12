import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException

from app import main
from app.core.config import Settings
from app.services.auth import require_admin, require_owner_workspace
from app.services.owner_access_audit_service import ALLOWED_ACTIONS, ALLOWED_RESOURCES
from app.services.owner_user_directory_service import list_owner_user_profiles


class OwnerUserDirectoryTests(unittest.TestCase):
    def test_directory_route_is_owner_only(self):
        expected = ("/api/owner/users", "GET")
        matches = [
            route for route in main.app.routes
            if getattr(route, "path", None) == expected[0]
            and expected[1] in (getattr(route, "methods", set()) or set())
        ]
        self.assertEqual(len(matches), 1)
        dependencies = {item.call for item in matches[0].dependant.dependencies}
        self.assertIn(require_owner_workspace, dependencies)
        self.assertNotIn(require_admin, dependencies)

    def test_owner_directory_audit_event_is_allowlisted(self):
        self.assertIn("owner.users.read", ALLOWED_ACTIONS)
        self.assertIn("owner_user_directory", ALLOWED_RESOURCES)

    def test_search_validation_rejects_filter_grammar(self):
        with self.assertRaises(HTTPException) as caught:
            list_owner_user_profiles(
                Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test"),
                query="ab),or(id.eq.*",
            )
        self.assertEqual(caught.exception.status_code, 422)

    @patch("app.services.owner_user_directory_service.httpx.get")
    def test_directory_is_bounded_and_reports_has_more(self, mocked_get):
        mocked = Mock()
        mocked.raise_for_status.return_value = None
        mocked.json.return_value = [
            {"user_id": "1", "username": "one"},
            {"user_id": "2", "username": "two"},
            {"user_id": "3", "username": "three"},
        ]
        mocked_get.return_value = mocked
        result = list_owner_user_profiles(
            Settings(supabase_url="https://example.supabase.co", supabase_service_role_key="test"),
            limit=2,
            offset=4,
        )
        self.assertEqual(len(result["items"]), 2)
        self.assertTrue(result["has_more"])
        self.assertEqual(result["offset"], 4)
        self.assertEqual(mocked_get.call_args.kwargs["params"]["limit"], "3")
        params = mocked_get.call_args.kwargs["params"]
        self.assertEqual(params["select"], "user_id,username,display_name,visibility,show_in_directory,created_at")
        self.assertEqual(params["visibility"], "eq.public")
        self.assertEqual(params["show_in_directory"], "eq.true")


if __name__ == "__main__":
    unittest.main()