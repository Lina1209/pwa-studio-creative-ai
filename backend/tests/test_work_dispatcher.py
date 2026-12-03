"""Tests for Pixel's non-executing plan builder."""
import unittest
from uuid import UUID

from app.services.work_dispatcher import create_work_plan
from app.services.work_policy import WorkBudget, WorkTaskKind


class WorkDispatcherTests(unittest.TestCase):
    def test_creates_plan_without_starting_execution(self):
        result = create_work_plan(
            requested_by_user_id="verified-user-123",
            instruction="Audit this repository's test setup.",
            task_kind=WorkTaskKind.REPOSITORY_AUDIT,
            budget=WorkBudget(remaining_tasks=1),
        )
        self.assertTrue(result.decision.allowed)
        self.assertIsNotNone(result.plan)
        self.assertIsInstance(result.plan.task_id, UUID)
        self.assertEqual(result.plan.agent_id, "pixel_work")
        self.assertEqual(result.plan.requested_by_user_id, "verified-user-123")
        self.assertEqual(result.plan.status, "planned_not_queued")
        self.assertFalse(result.plan.execution_started)

    def test_rejects_missing_authenticated_owner(self):
        result = create_work_plan(
            requested_by_user_id=" ",
            instruction="Do a review.",
            task_kind=WorkTaskKind.CODE_REVIEW,
            budget=WorkBudget(remaining_tasks=1),
        )
        self.assertIsNone(result.plan)
        self.assertEqual(result.decision.reason, "authenticated_owner_required")

    def test_does_not_create_plan_when_allowance_is_empty(self):
        result = create_work_plan(
            requested_by_user_id="verified-user-123",
            instruction="Review this change.",
            task_kind=WorkTaskKind.CODE_REVIEW,
            budget=WorkBudget(remaining_tasks=0),
        )
        self.assertIsNone(result.plan)
        self.assertEqual(result.decision.reason, "work_budget_exhausted")

    def test_plan_contains_only_read_only_capability_labels(self):
        result = create_work_plan(
            requested_by_user_id="verified-user-123",
            instruction="Inspect the repository.",
            task_kind=WorkTaskKind.REPOSITORY_AUDIT,
            budget=WorkBudget(remaining_tasks=1),
        )
        self.assertEqual(
            result.plan.allowed_actions,
            ("read_repository", "search_web", "analyze_files"),
        )


if __name__ == "__main__":
    unittest.main()
