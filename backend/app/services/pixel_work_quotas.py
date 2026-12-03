"""Fail-closed quota checks for Pixel Work planning.

These checks consume server-supplied usage snapshots only. They are not an
atomic ledger and must not be used as the sole production admission control.
The durable RPC must repeat every limit under the studio-account lock.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class PixelWorkQuotaPolicy:
    per_task_cap_micros: int
    user_daily_task_cap: int
    user_rolling_24h_task_cap: int
    global_daily_spend_cap_micros: int
    global_monthly_spend_cap_micros: int
    global_concurrency_cap: int

@dataclass(frozen=True)
class PixelWorkQuotaUsage:
    user_tasks_today: int
    user_tasks_rolling_24h: int
    global_daily_spend_micros: int
    global_monthly_spend_micros: int
    global_active_tasks: int

@dataclass(frozen=True)
class PixelWorkQuotaDecision:
    allowed: bool
    reason: str

def evaluate_pixel_work_quotas(*, reserve_micros: int, policy: PixelWorkQuotaPolicy, usage: PixelWorkQuotaUsage) -> PixelWorkQuotaDecision:
    """Check a server-calculated reservation against trusted usage counters."""
    values = (reserve_micros, policy.per_task_cap_micros, policy.user_daily_task_cap,
              policy.user_rolling_24h_task_cap, policy.global_daily_spend_cap_micros,
              policy.global_monthly_spend_cap_micros, policy.global_concurrency_cap,
              usage.user_tasks_today, usage.user_tasks_rolling_24h,
              usage.global_daily_spend_micros, usage.global_monthly_spend_micros,
              usage.global_active_tasks)
    if any(type(value) is not int or value < 0 for value in values):
        return PixelWorkQuotaDecision(False, "invalid_quota_snapshot")
    if reserve_micros == 0 or any(value == 0 for value in (
        policy.per_task_cap_micros, policy.user_daily_task_cap,
        policy.user_rolling_24h_task_cap, policy.global_daily_spend_cap_micros,
        policy.global_monthly_spend_cap_micros, policy.global_concurrency_cap)):
        return PixelWorkQuotaDecision(False, "invalid_or_disabled_quota")
    if reserve_micros > policy.per_task_cap_micros:
        return PixelWorkQuotaDecision(False, "per_task_cap_exceeded")
    if usage.user_tasks_today >= policy.user_daily_task_cap:
        return PixelWorkQuotaDecision(False, "user_daily_task_quota_exceeded")
    if usage.user_tasks_rolling_24h >= policy.user_rolling_24h_task_cap:
        return PixelWorkQuotaDecision(False, "user_rolling_24h_task_quota_exceeded")
    if usage.global_daily_spend_micros + reserve_micros > policy.global_daily_spend_cap_micros:
        return PixelWorkQuotaDecision(False, "global_daily_spend_cap_exceeded")
    if usage.global_monthly_spend_micros + reserve_micros > policy.global_monthly_spend_cap_micros:
        return PixelWorkQuotaDecision(False, "global_monthly_spend_cap_exceeded")
    if usage.global_active_tasks >= policy.global_concurrency_cap:
        return PixelWorkQuotaDecision(False, "global_concurrency_cap_exceeded")
    return PixelWorkQuotaDecision(True, "quota_approved_for_planning_only")
