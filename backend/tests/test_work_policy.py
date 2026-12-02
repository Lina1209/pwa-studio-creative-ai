"""Standard-library tests for the no-provider Pixel policy prototype."""
import unittest

from app.services.work_policy import (
    WorkAction,
    WorkBudget,
    WorkTaskKind,
    authorize_work_request,
    estimate_input_tokens,
    is_action_allowed,
)


class WorkPolicyTests(unittest.TestCase):
    def test_allows_bounded_research_for_planning_only(self):
        decision = authorize_work_request(
            task_kind=WorkTaskKind.RESEARCH,
            instruction="Compare two approaches and summarize trade-offs.",
            budget=WorkBudget(remaining_tasks=1),
        )
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.reason, "policy_approved_for_planning_only")

    def test_blocks_when_work_budget_is_empty(self):
        decision = authorize_work_request(
            task_kind=WorkTaskKind.CODE_REVIEW,
            instruction="Review this patch.",
            budget=WorkBudget(remaining_tasks=0),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "work_budget_exhausted")

    def test_blocks_oversized_input(self):
        decision = authorize_work_request(
            task_kind=WorkTaskKind.DOCUMENT,
            instruction="x" * 21,
            budget=WorkBudget(remaining_tasks=1, max_input_chars=20),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "input_limit_exceeded")

    def test_blocks_estimated_token_overage(self):
        decision = authorize_work_request(
            task_kind=WorkTaskKind.RESEARCH,
            instruction="x" * 31,
            budget=WorkBudget(remaining_tasks=1, max_estimated_tokens=10),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "estimated_token_limit_exceeded")
        self.assertEqual(decision.estimated_input_tokens, estimate_input_tokens("x" * 31))

    def test_blocks_empty_instruction(self):
        decision = authorize_work_request(
            task_kind=WorkTaskKind.RESEARCH,
            instruction="  ",
            budget=WorkBudget(remaining_tasks=1),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "empty_instruction")

    def test_only_read_only_actions_are_allowed(self):
        for action in (WorkAction.READ_REPOSITORY, WorkAction.SEARCH_WEB, WorkAction.ANALYZE_FILES):
            with self.subTest(action=action):
                self.assertTrue(is_action_allowed(action))

        for action in (
            WorkAction.CREATE_BRANCH, WorkAction.WRITE_FILE, WorkAction.RUN_CODE,
            WorkAction.DEPLOY, WorkAction.DATABASE_WRITE, WorkAction.MERGE,
            WorkAction.CHARGE_PAYMENT, WorkAction.DELETE_ASSET,
        ):
            with self.subTest(action=action):
                self.assertFalse(is_action_allowed(action))

    def test_invalid_task_kind_fails_closed(self):
        decision = authorize_work_request(
            task_kind="arbitrary",
            instruction="Do work",
            budget=WorkBudget(remaining_tasks=1),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unsupported_task_kind")


if __name__ == "__main__":
    unittest.main()
