"""Tests for the authenticated, planning-only Pixel Work boundary."""
import unittest

from app.services.auth import StudioUser
from app.services.pixel_work_admission import (
    PixelWorkServerPolicy,
    plan_authenticated_pixel_work,
)
from app.services.work_policy import WorkBudget, WorkTaskKind


class PixelWorkAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.principal = StudioUser(
            user_id="verified-user-from-jwt", email="creator@example.test", role="creator"
        )
        self.policy = PixelWorkServerPolicy(
            enabled=True, budget_account_id="studio-pixel-operating-account"
        )

    def test_requester_is_taken_only_from_verified_principal(self):
        result = plan_authenticated_pixel_work(
            principal=self.principal,
            instruction="Review repository architecture.",
            task_kind=WorkTaskKind.REPOSITORY_AUDIT,
            budget=WorkBudget(remaining_tasks=1),
            server_policy=self.policy,
        )
        self.assertTrue(result.decision.allowed)
        self.assertEqual(result.plan.requested_by_user_id, "verified-user-from-jwt")
        self.assertEqual(result.budget_account_id, "studio-pixel-operating-account")
        self.assertEqual(result.plan.agent_id, "pixel_work")
        self.assertEqual(result.plan.status, "planned_not_queued")
        self.assertFalse(result.plan.execution_started)

    def test_raw_client_identity_is_rejected(self):
        result = plan_authenticated_pixel_work(
            principal={"user_id": "attacker-selected-user"},
            instruction="Review.",
            task_kind=WorkTaskKind.CODE_REVIEW,
            budget=WorkBudget(remaining_tasks=1),
            server_policy=self.policy,
        )
        self.assertIsNone(result.plan)
        self.assertEqual(result.decision.reason, "verified_user_required")

    def test_client_cannot_supply_budget_account_or_price_arguments(self):
        # The public function has no requester override, account override,
        # provider/model, price, or approval flag parameters.
        with self.assertRaises(TypeError):
            plan_authenticated_pixel_work(
                principal=self.principal,
                instruction="Review.",
                task_kind=WorkTaskKind.CODE_REVIEW,
                budget=WorkBudget(remaining_tasks=1),
                server_policy=self.policy,
                requested_by_user_id="attacker",
                budget_account_id="attacker-account",
                model="expensive-model",
                price=999,
                owner_approved=True,
            )

    def test_disabled_pixel_fails_closed_without_creating_plan(self):
        policy = PixelWorkServerPolicy(
            enabled=False, budget_account_id="studio-pixel-operating-account"
        )
        result = plan_authenticated_pixel_work(
            principal=self.principal,
            instruction="Research.",
            task_kind=WorkTaskKind.RESEARCH,
            budget=WorkBudget(remaining_tasks=1),
            server_policy=policy,
        )
        self.assertIsNone(result.plan)
        self.assertEqual(result.decision.reason, "pixel_work_disabled")

    def test_missing_server_account_fails_closed(self):
        policy = PixelWorkServerPolicy(enabled=True, budget_account_id=" ")
        result = plan_authenticated_pixel_work(
            principal=self.principal,
            instruction="Research.",
            task_kind=WorkTaskKind.RESEARCH,
            budget=WorkBudget(remaining_tasks=1),
            server_policy=policy,
        )
        self.assertIsNone(result.plan)
        self.assertEqual(result.decision.reason, "pixel_budget_account_not_configured")

    def test_exhausted_allowance_fails_closed(self):
        result = plan_authenticated_pixel_work(
            principal=self.principal,
            instruction="Research.",
            task_kind=WorkTaskKind.RESEARCH,
            budget=WorkBudget(remaining_tasks=0),
            server_policy=self.policy,
        )
        self.assertIsNone(result.plan)
        self.assertEqual(result.decision.reason, "work_budget_exhausted")


if __name__ == "__main__":
    unittest.main()
