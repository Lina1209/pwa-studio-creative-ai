import unittest
from dataclasses import replace
from app.services.pixel_work_quotas import PixelWorkQuotaPolicy, PixelWorkQuotaUsage, evaluate_pixel_work_quotas

class PixelWorkQuotaTests(unittest.TestCase):
    def setUp(self):
        self.policy = PixelWorkQuotaPolicy(500, 5, 8, 5000, 50000, 3)
        self.usage = PixelWorkQuotaUsage(1, 2, 1000, 9000, 1)

    def decide(self, **changes):
        return evaluate_pixel_work_quotas(reserve_micros=100, policy=self.policy, usage=replace(self.usage, **changes))

    def test_all_quotas_allow_within_limits(self):
        self.assertTrue(self.decide().allowed)

    def test_user_daily_quota(self):
        self.assertEqual(self.decide(user_tasks_today=5).reason, "user_daily_task_quota_exceeded")

    def test_user_rolling_24h_quota(self):
        self.assertEqual(self.decide(user_tasks_rolling_24h=8).reason, "user_rolling_24h_task_quota_exceeded")

    def test_global_daily_spend_includes_reservation(self):
        self.assertEqual(self.decide(global_daily_spend_micros=4950).reason, "global_daily_spend_cap_exceeded")

    def test_global_monthly_spend_includes_reservation(self):
        self.assertEqual(self.decide(global_monthly_spend_micros=49950).reason, "global_monthly_spend_cap_exceeded")

    def test_global_concurrency(self):
        self.assertEqual(self.decide(global_active_tasks=3).reason, "global_concurrency_cap_exceeded")

    def test_per_task_cap(self):
        result = evaluate_pixel_work_quotas(reserve_micros=501, policy=self.policy, usage=self.usage)
        self.assertEqual(result.reason, "per_task_cap_exceeded")

    def test_invalid_usage_fails_closed(self):
        self.assertEqual(self.decide(user_tasks_today=-1).reason, "invalid_quota_snapshot")
        self.assertEqual(self.decide(global_active_tasks=True).reason, "invalid_quota_snapshot")

if __name__ == "__main__":
    unittest.main()
