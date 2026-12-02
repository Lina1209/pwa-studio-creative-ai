"""Standard-library tests for Pixel's no-provider planning policy."""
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

    def test_blocks_empty_allowance(self):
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
        instruction = "x" * 31
        decision = authorize_work_request(
            task_kind=WorkTaskKind.RESEARCH,
            instruction=instruction,
            budget=WorkBudget(remaining_tasks=1, max_estimated_tokens=10),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "estimated_token_limit_exceeded")
        self.assertEqual(decision.estimated_input_tokens, estimate_input_tokens(instruction))

    def test_blocks_empty_instruction(self):
        decision = authorize_work_request(
            task_kind=WorkTaskKind.RESEARCH,
            instruction="  ",
            budget=WorkBudget(remaining_tasks=1),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "empty_instruction")

    def test_unknown_task_kind_fails_closed(self):
        decision = authorize_work_request(
            task_kind="arbitrary",
            instruction="Do work",
            budget=WorkBudget(remaining_tasks=1),
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unsupported_task_kind")

    def test_invalid_or_negative_budget_fails_closed(self):
        for budget in (
            None,
            WorkBudget(remaining_tasks=-1),
            WorkBudget(remaining_tasks=1, max_input_chars=-1),
            WorkBudget(remaining_tasks=1, max_output_tokens=0),
            WorkBudget(remaining_tasks=1, max_estimated_tokens=-1),
        ):
            with self.subTest(budget=budget):
                decision = authorize_work_request(
                    task_kind=WorkTaskKind.RESEARCH,
                    instruction="Inspect safely.",
                    budget=budget,
                )
                self.assertFalse(decision.allowed)
                self.assertEqual(decision.reason, "invalid_budget_configuration")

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

        self.assertFalse(is_action_allowed("write_file"))


if __name__ == "__main__":
    unittest.main()
