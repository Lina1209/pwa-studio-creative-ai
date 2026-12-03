"""Versioned per-unit pricing for non-token and modality-specific usage.

Rates are injected from verified provider documentation at runtime. No
provider price is embedded in this module and no billing side effect occurs.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.services.provider_contract import UsageMeasurement, UsageUnit


class UnitPricingError(ValueError):
    """Invalid per-unit price snapshot."""


class UnitPricingUnavailable(RuntimeError):
    """A complete trustworthy estimate cannot be calculated."""


def _decimal_rate(unit: UsageUnit, value: Decimal | str | int) -> Decimal:
    try:
        rate = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise UnitPricingError(f"invalid price for {unit.value}") from None
    if not rate.is_finite() or rate < 0:
        raise UnitPricingError(f"price for {unit.value} must be finite and non-negative")
    return rate


@dataclass(frozen=True, slots=True)
class UnitPriceSnapshot:
    provider: str
    model: str
    version: str
    effective_from: str
    rates_usd_per_unit: tuple[tuple[UsageUnit, Decimal | str | int], ...]

    def __post_init__(self) -> None:
        for name in ("provider", "model", "version", "effective_from"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise UnitPricingError(f"{name} must be a non-empty trimmed string")
        seen: set[UsageUnit] = set()
        normalized: list[tuple[UsageUnit, Decimal]] = []
        for unit, raw_rate in self.rates_usd_per_unit:
            if not isinstance(unit, UsageUnit):
                raise UnitPricingError("unsupported usage unit in price snapshot")
            if unit in seen:
                raise UnitPricingError(f"duplicate price for {unit.value}")
            seen.add(unit)
            normalized.append((unit, _decimal_rate(unit, raw_rate)))
        if not normalized:
            raise UnitPricingError("at least one unit price is required")
        object.__setattr__(self, "rates_usd_per_unit", tuple(normalized))


@dataclass(frozen=True, slots=True)
class UnitCostEstimate:
    provider: str
    model: str
    pricing_version: str
    currency: str
    line_items_usd: tuple[tuple[UsageUnit, Decimal], ...]
    total_cost_usd: Decimal

    @property
    def total_micro_usd(self) -> int:
        return int((self.total_cost_usd * Decimal("1000000")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        ))


def estimate_unit_cost(
    usage: UsageMeasurement,
    prices: UnitPriceSnapshot,
) -> UnitCostEstimate:
    """Price every reported unit; missing rates fail closed, never assume zero."""
    rates = dict(prices.rates_usd_per_unit)
    missing = set(usage.values) - set(rates)
    if missing:
        names = ", ".join(sorted(unit.value for unit in missing))
        raise UnitPricingUnavailable(f"missing prices for usage units: {names}")
    lines = tuple(
        (unit, Decimal(quantity) * rates[unit])
        for unit, quantity in sorted(usage.values.items(), key=lambda item: item[0].value)
    )
    total = sum((amount for _, amount in lines), Decimal("0"))
    return UnitCostEstimate(
        provider=prices.provider,
        model=prices.model,
        pricing_version=prices.version,
        currency="USD",
        line_items_usd=lines,
        total_cost_usd=total,
    )
