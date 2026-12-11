"""Server-side entitlement rules for guest trials and subscription refreshes.

Pure policy only: this module does not grant credits, persist guest identity, or call
providers. Runtime grants must be backed by the durable credit ledger and an
idempotent scheduler/transaction before being enabled.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta


GUEST_TRIAL_GENERATIONS = 3
SUBSCRIPTION_REFRESH_INTERVAL = timedelta(hours=24)

GUEST_ELIGIBLE_OPERATIONS = frozenset({
    "image",
    "short_video",
    "short_music",
    "speech",
})
DURATION_LIMITED_GUEST_OPERATIONS = frozenset({"short_video", "short_music"})
GUEST_BLOCKED_LONG_FORM_OPERATIONS = frozenset({
    "full_song",
    "long_music",
    "long_video",
    "feature_length_video",
})


@dataclass(frozen=True)
class GuestTrialDecision:
    eligible: bool
    reason: str


@dataclass(frozen=True)
class SubscriptionRefreshDecision:
    due: bool
    refresh_at: datetime | None
    credits_to_grant: int


def evaluate_guest_trial(
    operation_type: str,
    *,
    duration_seconds: int | None = None,
    standard_duration_cap_seconds: int | None = None,
) -> GuestTrialDecision:
    """Check whether one of a guest's three trial passes may cover this operation.

    Short video/music limits must come from a verified provider capability. If the
    cap is unknown, the guest request fails closed instead of guessing a duration.
    """
    operation = (operation_type or "").strip().lower()
    if operation in GUEST_BLOCKED_LONG_FORM_OPERATIONS:
        return GuestTrialDecision(False, "subscription_required_for_long_form")
    if operation not in GUEST_ELIGIBLE_OPERATIONS:
        return GuestTrialDecision(False, "operation_not_in_guest_trial")
    if operation in DURATION_LIMITED_GUEST_OPERATIONS:
        if (
            type(duration_seconds) is not int
            or duration_seconds <= 0
            or type(standard_duration_cap_seconds) is not int
            or standard_duration_cap_seconds <= 0
        ):
            return GuestTrialDecision(False, "verified_standard_duration_cap_required")
        if duration_seconds > standard_duration_cap_seconds:
            return GuestTrialDecision(False, "subscription_required_for_long_form")
    return GuestTrialDecision(True, "one_guest_trial_pass")


def subscription_refresh_decision(
    *,
    available_credits: int,
    exhausted_at: datetime | None,
    now: datetime,
    credits_per_refresh: int,
    interval: timedelta = SUBSCRIPTION_REFRESH_INTERVAL,
) -> SubscriptionRefreshDecision:
    """Refresh a subscriber's allowance 24h after the balance reaches zero.

    Unused credits are not erased by a calendar reset. The next cooldown starts
    only when the current allowance is exhausted. Amounts remain tariff-configured
    and are deliberately not hard-coded before unit economics are approved.
    """
    if type(available_credits) is not int or available_credits < 0:
        raise ValueError("available_credits must be a non-negative integer")
    if type(credits_per_refresh) is not int or credits_per_refresh <= 0:
        raise ValueError("credits_per_refresh must be a positive integer")
    if interval <= timedelta(0):
        raise ValueError("interval must be positive")
    if now.tzinfo is None or (exhausted_at is not None and exhausted_at.tzinfo is None):
        raise ValueError("timestamps must be timezone-aware")
    if available_credits > 0 or exhausted_at is None:
        return SubscriptionRefreshDecision(False, None, 0)
    refresh_at = exhausted_at + interval
    if now < refresh_at:
        return SubscriptionRefreshDecision(False, refresh_at, 0)
    return SubscriptionRefreshDecision(True, refresh_at, credits_per_refresh)
