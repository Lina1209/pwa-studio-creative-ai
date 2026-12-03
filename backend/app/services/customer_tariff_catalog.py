"""Versioned customer tariff catalog, separate from provider spend.

Pure calculation only: no persisted prices, payment calls, wallet mutations,
foreign-exchange conversion, or provider network access. Every billable unit
must have an explicitly configured provider rate and customer-credit rate.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Mapping

from app.services.provider_contract import UsageMeasurement, UsageUnit


class TariffError(ValueError):
    """Invalid tariff catalog or quote input."""


class TariffUnavailable(RuntimeError):
    """A complete quote cannot be calculated from the active tariff snapshot."""


def _rate(value: Decimal | str | int, label: str) -> Decimal:
    if isinstance(value, bool):
        raise TariffError(f"{label} must be a decimal rate")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise TariffError(f"{label} must be a decimal rate") from None
    if not parsed.is_finite() or parsed < 0:
        raise TariffError(f"{label} must be finite and non-negative")
    return parsed


@dataclass(frozen=True, slots=True)
class TariffUnitRate:
    unit: UsageUnit
    provider_usd_per_unit: Decimal | str | int
    customer_credits_per_unit: int

    def __post_init__(self) -> None:
        if not isinstance(self.unit, UsageUnit):
            raise TariffError("unsupported tariff usage unit")
        object.__setattr__(
            self, "provider_usd_per_unit",
            _rate(self.provider_usd_per_unit, "provider_usd_per_unit"),
        )
        credits = self.customer_credits_per_unit
        if isinstance(credits, bool) or not isinstance(credits, int) or credits < 0:
            raise TariffError("customer credits per unit must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class TariffSnapshot:
    tariff_id: str
    version: int
    effective_from: str
    rates: tuple[TariffUnitRate, ...]

    def __post_init__(self) -> None:
        for name in ("tariff_id", "effective_from"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise TariffError(f"{name} must be a non-empty trimmed string")
        if isinstance(self.version, bool) or not isinstance(self.version, int) or self.version < 1:
            raise TariffError("tariff version must be a positive integer")
        if not self.rates:
            raise TariffError("tariff snapshot must contain at least one rate")
        units = [rate.unit for rate in self.rates]
        if len(units) != len(set(units)):
            raise TariffError("tariff snapshot contains duplicate usage units")


@dataclass(frozen=True, slots=True)
class CustomerTariffQuote:
    quote_id: str
    tariff_id: str
    tariff_version: int
    request_fingerprint: str
    currency: str
    provider_cost_usd: Decimal
    provider_cost_micro_usd: int
    customer_credits: int
    is_estimated: bool


def quote_customer_tariff(
    *,
    quote_id: str,
    request_fingerprint: str,
    usage: UsageMeasurement,
    snapshot: TariffSnapshot,
) -> CustomerTariffQuote:
    """Calculate provider spend and customer credits independently.

    Provider rates record provider economics. Customer credit rates are
    explicit business policy; never derive them from provider cost, FX or margin.
    """
    for name, value in (("quote_id", quote_id), ("request_fingerprint", request_fingerprint)):
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise TariffError(f"{name} must be a non-empty trimmed string")
    if len(request_fingerprint) != 64 or any(c not in "0123456789abcdef" for c in request_fingerprint):
        raise TariffError("request_fingerprint must be a lowercase SHA-256 hex digest")

    rates: Mapping[UsageUnit, TariffUnitRate] = {item.unit: item for item in snapshot.rates}
    missing = set(usage.values) - set(rates)
    if missing:
        raise TariffUnavailable(
            "missing tariff rates for: " + ", ".join(sorted(unit.value for unit in missing))
        )

    provider_cost = Decimal("0")
    customer_credits = 0
    for unit, quantity in usage.values.items():
        rate = rates[unit]
        provider_cost += Decimal(quantity) * rate.provider_usd_per_unit
        customer_credits += quantity * rate.customer_credits_per_unit

    micro = int((provider_cost * Decimal("1000000")).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    ))
    return CustomerTariffQuote(
        quote_id=quote_id,
        tariff_id=snapshot.tariff_id,
        tariff_version=snapshot.version,
        request_fingerprint=request_fingerprint,
        currency="USD",
        provider_cost_usd=provider_cost,
        provider_cost_micro_usd=micro,
        customer_credits=customer_credits,
        is_estimated=usage.is_estimated,
    )
