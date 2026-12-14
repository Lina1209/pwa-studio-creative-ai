import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.schemas import AgentPlanRequest
from app.services.auth import StudioUser
from app import main as api_main

from app.services.agent_dispatcher import (
    ROLES,
    build_agent_plan,
    serialize_agent_plan,
)


class AgentDispatcherTests(unittest.TestCase):
    def test_feature_design_returns_expected_ordered_roles(self):
        plan = build_agent_plan("feature_design")
        self.assertEqual(
            [role.role_id for role in plan.roles],
            ["architect", "security_reviewer", "reality_checker"],
        )

    def test_security_review_does_not_include_architect(self):
        plan = build_agent_plan("security_review")
        self.assertEqual(
            [role.role_id for role in plan.roles],
            ["security_reviewer", "reality_checker"],
        )

    def test_all_roles_are_non_executing(self):
        for role in ROLES.values():
            self.assertFalse(role.can_execute_changes)
            self.assertIn(role.access_level, {
                "plan_only", "read_only_review", "test_plan_only"
            })

    def test_plan_has_no_external_or_write_access(self):
        result = serialize_agent_plan(build_agent_plan("release_readiness"))
        self.assertEqual(result["mode"], "dry_run")
        self.assertFalse(result["external_calls_enabled"])
        self.assertFalse(result["write_access_enabled"])
        self.assertTrue(all(not role["can_execute_changes"] for role in result["roles"]))

    def test_unknown_task_type_fails_closed(self):
        for task_type in ("", "payment", "deploy", "run arbitrary prompt", None):
            with self.subTest(task_type=task_type):
                with self.assertRaises(ValueError):
                    build_agent_plan(task_type)

    def test_task_type_is_normalized(self):
        plan = build_agent_plan("  SECURITY_REVIEW ")
        self.assertEqual(plan.task_type, "security_review")

    def test_api_endpoint_is_disabled_by_default(self):
        original = api_main.settings
        api_main.settings = Settings(agent_dispatcher_enabled=False)
        try:
            with self.assertRaises(HTTPException) as caught:
                api_main.create_agent_execution_plan(
                    AgentPlanRequest(task_type="security_review"),
                    StudioUser(user_id="11111111-1111-4111-8111-111111111111",
                               email=None, role="creator"),
                )
            self.assertEqual(caught.exception.status_code, 404)
        finally:
            api_main.settings = original

    def test_enabled_api_endpoint_returns_dry_run_plan_only(self):
        original = api_main.settings
        api_main.settings = Settings(agent_dispatcher_enabled=True)
        try:
            with patch("app.main.ensure_user_not_suspended") as safety_check:
                result = api_main.create_agent_execution_plan(
                    AgentPlanRequest(task_type="security_review"),
                    StudioUser(user_id="11111111-1111-4111-8111-111111111111",
                               email=None, role="creator"),
                )
            safety_check.assert_called_once()
            self.assertEqual(result["mode"], "dry_run")
            self.assertFalse(result["external_calls_enabled"])
            self.assertFalse(result["write_access_enabled"])
            self.assertEqual(
                [role["role_id"] for role in result["roles"]],
                ["security_reviewer", "reality_checker"],
            )
        finally:
            api_main.settings = original


if __name__ == "__main__":
    unittest.main()
