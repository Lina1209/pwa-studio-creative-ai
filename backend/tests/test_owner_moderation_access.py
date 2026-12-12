import unittest

from app import main
from app.services.auth import require_admin, require_owner_workspace
from app.services.owner_access_audit_service import ALLOWED_ACTIONS, ALLOWED_RESOURCES


class OwnerModerationAccessRegressionTests(unittest.TestCase):
    def test_moderation_routes_are_owner_only_not_generic_admin(self):
        expected = {
            ("/api/admin/reports", "GET"),
            ("/api/admin/reports/{report_id}", "PATCH"),
            ("/api/admin/suspensions", "GET"),
            ("/api/admin/suspensions", "POST"),
            ("/api/admin/suspensions/revoke", "POST"),
        }
        actual = set()
        for route in main.app.routes:
            path = getattr(route, "path", None)
            methods = getattr(route, "methods", set()) or set()
            for method in methods:
                key = (path, method)
                if key in expected:
                    actual.add(key)
                    dependencies = {item.call for item in route.dependant.dependencies}
                    with self.subTest(path=path, method=method):
                        self.assertIn(require_owner_workspace, dependencies)
                        self.assertNotIn(require_admin, dependencies)
        self.assertEqual(actual, expected)

    def test_owner_moderation_audit_events_are_allowlisted(self):
        self.assertIn("owner.moderation.read", ALLOWED_ACTIONS)
        self.assertIn("owner.moderation.manage", ALLOWED_ACTIONS)
        self.assertIn("moderation_reports", ALLOWED_RESOURCES)
        self.assertIn("moderation_suspensions", ALLOWED_RESOURCES)


if __name__ == "__main__":
    unittest.main()
