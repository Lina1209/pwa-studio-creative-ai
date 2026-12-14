"""Fail-closed Kling 4.0 Omni cost estimation.

The unit-to-USD conversion is account-specific and must be supplied only after
the studio owner verifies it in the Kling account. No default or guessed rate.
This module does not reserve credits, provider spend, enqueue jobs, or call Kling.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_HALF_UP

from fastapi import HTTPException

# Kling 4.0 Omni documented billing units per output second, no video input.
_UNITS_PER_SECOND = {"720p": Decimal("1.0"), "1080p": Decimal("1.5"), "4k": Decimal("3.5")}


def quote_kling_video_cost(
    *, duration_seconds: int, resolution: str,
    unit_usd_rate: str | None, price_version: str | None,
    dynamic_range: str = "sdr",
) -> dict:
    """Return a deterministic provider-cost estimate; refuse unverified pricing."""
    if type(duration_seconds) is not int or not 3 <= duration_seconds <= 30:
        raise HTTPException(status_code=422, detail="Длительность Kling должна быть от 3 до 30 секунд.")
    if resolution not in _UNITS_PER_SECOND:
        raise HTTPException(status_code=422, detail="Неподдерживаемое разрешение Kling.")
    if dynamic_range not in {"sdr", "hdr"} or (dynamic_range == "hdr" and resolution == "720p"):
        raise HTTPException(status_code=422, detail="HDR доступен только для 1080p и 4K.")
    if not isinstance(price_version, str) or not price_version.strip() or len(price_version) > 100:
        raise HTTPException(status_code=503, detail="Цена Kling не подтверждена владельцем студии.")
    if not isinstance(unit_usd_rate, str) or not unit_usd_rate.strip():
        raise HTTPException(status_code=503, detail="Не задан подтверждённый курс Kling billing unit к USD.")
    try:
        rate = Decimal(unit_usd_rate)
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Курс Kling billing unit некорректен.") from exc
    if not rate.is_finite() or rate <= 0 or rate > Decimal("1000"):
        raise HTTPException(status_code=503, detail="Курс Kling billing unit не прошёл проверку.")
    base_units = _UNITS_PER_SECOND[resolution] * duration_seconds
    hdr_units_per_second = {"1080p": Decimal("0.3"), "4k": Decimal("0.5")}
    hdr_units = hdr_units_per_second.get(resolution, Decimal("0")) * duration_seconds if dynamic_range == "hdr" else Decimal("0")
    units = base_units + hdr_units
    cost = (units * rate).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    if cost <= 0:
        raise HTTPException(status_code=503, detail="Не удалось рассчитать положительную стоимость Kling.")
    # Studio accounting convention: 100 internal credits per $1 provider cost.
    # This is cost accounting only; retail pricing/markup is intentionally separate.
    credits = int((cost * Decimal("100")).to_integral_value(rounding=ROUND_CEILING))
    return {
        "provider": "kling",
        "model": "kling-4.0-omni",
        "duration_seconds": duration_seconds,
        "resolution": resolution,
        "dynamic_range": dynamic_range,
        "base_billing_units": str(base_units),
        "hdr_billing_units": str(hdr_units),
        "billing_units": str(units),
        "unit_usd_rate": str(rate),
        "estimated_cost_usd": str(cost),
        "estimated_cost_credits": credits,
        "price_version": price_version.strip(),
        "cost_basis": "estimated",
        "provider_submission_enabled": False,
        "reservation_created": False,
    }
