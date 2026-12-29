from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_UP
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import Settings
from app.services.provider_budget_service import reserve_provider_spend, finish_provider_spend
from app.services.token_budget_service import _is_configured_owner

USD_QUANTUM = Decimal("0.000001")
RESERVATION_MARGIN = Decimal("1.25")


def reserve_google_speech_request(
    settings: Settings, *, user_id: str, duration_seconds: float, channels: int,
) -> dict:
    """Reserve a conservative upper bound before calling Google Speech v1.

    The configured rate must match the server's active Google billing contract.
    Duration is rounded up to one-second billing increments and each channel is
    billed separately. We deliberately do not assume the monthly free allowance
    remains available to this request.
    """
    raw_rate = settings.google_speech_price_usd_per_minute
    price_version = (settings.google_speech_price_version or "").strip()
    try:
        rate = Decimal(str(raw_rate))
    except (InvalidOperation, TypeError, ValueError):
        rate = Decimal("0")
    if not rate.is_finite() or rate <= 0 or not price_version:
        raise HTTPException(
            status_code=503,
            detail="Для Google Speech не настроен подтверждённый тариф. Вызов остановлен.",
        )
    if not isinstance(duration_seconds, (int, float)) or duration_seconds <= 0 or channels not in {1, 2}:
        raise HTTPException(status_code=422, detail="Некорректная длительность или число аудиоканалов.")

    billed_seconds = Decimal(str(duration_seconds)).to_integral_value(rounding=ROUND_CEILING)
    billable_channel_seconds = billed_seconds * Decimal(channels)
    estimated_cost = (rate * billable_channel_seconds / Decimal("60")).quantize(
        USD_QUANTUM, rounding=ROUND_UP
    )
    if estimated_cost <= 0:
        estimated_cost = USD_QUANTUM
    reserve_amount = (estimated_cost * RESERVATION_MARGIN).quantize(USD_QUANTUM, rounding=ROUND_UP)
    quote_id = str(uuid4())

    # This reservation is mandatory for owner and non-owner alike. Speech currently
    # has no internal-credit charge path; owner exemption must never waive provider spend.
    reserve_provider_spend(
        settings, "google_speech", quote_id, user_id, float(reserve_amount)
    )
    return {
        "quote_id": quote_id,
        "provider": "google_speech",
        "price_version": price_version,
        "estimated_cost_usd": estimated_cost,
        "reserved_usd": reserve_amount,
        "owner_credit_exempt": _is_configured_owner(settings, user_id),
        "billed_channel_seconds": int(billable_channel_seconds),
    }


def settle_google_speech_request(settings: Settings, reservation: dict, *, succeeded: bool) -> None:
    if succeeded:
        # Google does not return a billable-cost field in this synchronous response.
        # Settle conservatively at the configured public-rate estimate; invoice
        # reconciliation remains authoritative if the actual account charge differs.
        finish_provider_spend(
            settings,
            reservation["quote_id"],
            "settled",
            actual_cost_usd=float(reservation["estimated_cost_usd"]),
            note=(
                f"google_speech_v1_standard_estimate_{reservation['price_version']};"
                f"channels_seconds={reservation['billed_channel_seconds']};"
                "conservative_no_free_quota_assumption"
            ),
        )
        return
    finish_provider_spend(
        settings,
        reservation["quote_id"],
        "uncertain",
        note="google_speech_request_failed_charge_status_requires_reconciliation",
    )
