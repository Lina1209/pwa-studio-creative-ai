import unittest
from datetime import datetime, timedelta, timezone

from app.services.entitlement_policy import (
    GUEST_TRIAL_GENERATIONS,
    SUBSCRIPTION_REFRESH_INTERVAL,
    evaluate_guest_trial,
    subscription_refresh_decision,
)


class EntitlementPolicyTests(unittest.TestCase):
    def test_guest_gets_three_selectable_standard_generation_passes(self):
        self.assertEqual(GUEST_TRIAL_GENERATIONS, 3)
        self.assertTrue(evaluate_guest_trial("image").eligible)
        self.assertTrue(evaluate_guest_trial(
            "short_video", duration_seconds=12, standard_duration_cap_seconds=15
        ).eligible)
        self.assertTrue(evaluate_guest_trial(
            "short_music", duration_seconds=20, standard_duration_cap_seconds=30
        ).eligible)

    def test_guest_long_song_and_long_video_require_subscription(self):
        for operation in ("full_song", "long_music", "long_video", "feature_length_video"):
            decision = evaluate_guest_trial(operation)
            self.assertFalse(decision.eligible)
            self.assertEqual(decision.reason, "subscription_required_for_long_form")

    def test_guest_duration_cap_must_be_verified_and_enforced(self):
        missing = evaluate_guest_trial("short_video", duration_seconds=10)
        too_long = evaluate_guest_trial(
            "short_video", duration_seconds=16, standard_duration_cap_seconds=15
        )
        self.assertFalse(missing.eligible)
        self.assertEqual(missing.reason, "verified_standard_duration_cap_required")
        self.assertFalse(too_long.eligible)
        self.assertEqual(too_long.reason, "subscription_required_for_long_form")

    def test_subscription_refresh_waits_full_24_hours_after_exhaustion(self):
        exhausted = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
        before = subscription_refresh_decision(
            available_credits=0, exhausted_at=exhausted,
            now=exhausted + timedelta(hours=23, minutes=59), credits_per_refresh=150,
        )
        due = subscription_refresh_decision(
            available_credits=0, exhausted_at=exhausted,
            now=exhausted + timedelta(hours=24), credits_per_refresh=150,
        )
        self.assertFalse(before.due)
        self.assertEqual(before.refresh_at, exhausted + SUBSCRIPTION_REFRESH_INTERVAL)
        self.assertTrue(due.due)
        self.assertEqual(due.credits_to_grant, 150)

    def test_remaining_subscription_credits_do_not_trigger_or_erase_allowance(self):
        now = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        decision = subscription_refresh_decision(
            available_credits=7, exhausted_at=now - timedelta(days=4),
            now=now, credits_per_refresh=150,
        )
        self.assertFalse(decision.due)
        self.assertEqual(decision.credits_to_grant, 0)

    def test_no_exhaustion_timestamp_means_no_automatic_refresh(self):
        now = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        decision = subscription_refresh_decision(
            available_credits=0, exhausted_at=None, now=now, credits_per_refresh=150,
        )
        self.assertFalse(decision.due)

    def test_invalid_or_naive_policy_inputs_fail_closed(self):
        now = datetime(2026, 12, 12, 8, 0, tzinfo=timezone.utc)
        with self.assertRaises(ValueError):
            subscription_refresh_decision(
                available_credits=-1, exhausted_at=None, now=now, credits_per_refresh=1,
            )
        with self.assertRaises(ValueError):
            subscription_refresh_decision(
                available_credits=0, exhausted_at=datetime(2026, 12, 10),
                now=now, credits_per_refresh=1,
            )


if __name__ == "__main__":
    unittest.main()
