"""Provider-neutral AI usage and pricing contracts.

Rates are supplied as an explicit, versioned snapshot. This module contains
no provider calls, network access, database writes, or hard-coded prices.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal


class PricingError(ValueError):
    """Invalid usage or pricing data."""


class PricingUnavailable(RuntimeError):
    """A trustworthy estimate cannot be calculated from the supplied snapshot."""


def _non_negative_int(name: str, value: int | None) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise PricingError(f"{name} must be a non-negative integer or None")


def _rate(name: str, value: Decimal | str | int | None) -> Decimal | None:
    if value is None:
        return None
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise PricingError(f"{name} must be a finite non-negative decimal") from None
    if not parsed.is_finite() or parsed < 0:
        raise PricingError(f"{name} must be a finite non-negative decimal")
    return parsed


@dataclass(frozen=True, slots=True)
class TokenUsage:
    """Provider-reported token usage; cached input is a subset of input."""

    input_tokens: int | None
    output_tokens: int | None
    cached_input_tokens: int = 0

    def __post_init__(self) -> None:
        _non_negative_int("input_tokens", self.input_tokens)
        _non_negative_int("output_tokens", self.output_tokens)
        if self.cached_input_tokens is None:
            raise PricingError("cached_input_tokens must be a non-negative integer")
        _non_negative_int("cached_input_tokens", self.cached_input_tokens)
        if self.input_tokens is None and self.cached_input_tokens:
            raise PricingError("cached input cannot be reported without input_tokens")
        if self.input_tokens is not None and self.cached_input_tokens > self.input_tokens:
            raise PricingError("cached_input_tokens cannot exceed input_tokens")


@dataclass(frozen=True, slots=True)
class TokenPriceSnapshot:
    """Versioned USD-per-million-token rates for one provider/model pair."""

    provider: str
    model: str
    version: str
    effective_from: str
    input_usd_per_million: Decimal | str
    output_usd_per_million: Decimal | str
    cached_input_usd_per_million: Decimal | str | None = None

    def __post_init__(self) -> None:
        for name in ("provider", "model", "version", "effective_from"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise PricingError(f"{name} must be a non-empty trimmed string")
        for name in (
            "input_usd_per_million",
            "output_usd_per_million",
            "cached_input_usd_per_million",
        ):
            object.__setattr__(self, name, _rate(name, getattr(self, name)))


@dataclass(frozen=True, slots=True)
class CostEstimate:
    provider: str
    model: str
    pricing_version: str
    input_cost_usd: Decimal
    cached_input_cost_usd: Decimal
    output_cost_usd: Decimal
    total_cost_usd: Decimal

    @property
    def total_micro_usd(self) -> int:
        """Rounded integer micro-USD for ledger storage."""
        return int((self.total_cost_usd * Decimal("1000000")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        ))


def token_usage_from_counts(
    input_tokens: int | None,
    output_tokens: int | None,
    cached_input_tokens: int | None,
) -> TokenUsage:
    """Build billable token usage without guessing missing cache metadata.

    Callers for providers without cache billing should pass an explicit zero.
    For cache-aware providers, an unknown cache count must remain unknown and
    prevent a pricing estimate rather than silently becoming zero.
    """
    if input_tokens is None or output_tokens is None or cached_input_tokens is None:
        raise PricingUnavailable("input, output, and cached-input token counts are required")
    return TokenUsage(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cached_input_tokens=cached_input_tokens,
    )


def estimate_token_cost(
    usage: TokenUsage,
    prices: TokenPriceSnapshot,
) -> CostEstimate:
    """Estimate token cost using the exact supplied pricing snapshot.

    Unknown token counts or missing cached-token pricing fail closed; callers
    must not silently treat unknown usage as zero or reuse an unrelated rate.
    """
    if usage.input_tokens is None or usage.output_tokens is None:
        raise PricingUnavailable("input and output token counts are required")
    if usage.cached_input_tokens and prices.cached_input_usd_per_million is None:
        raise PricingUnavailable("cached-input price is missing from this pricing snapshot")

    million = Decimal("1000000")
    uncached_input = usage.input_tokens - usage.cached_input_tokens
    cached_rate = prices.cached_input_usd_per_million or Decimal("0")
    input_cost = Decimal(uncached_input) * prices.input_usd_per_million / million
    cached_cost = Decimal(usage.cached_input_tokens) * cached_rate / million
    output_cost = Decimal(usage.output_tokens) * prices.output_usd_per_million / million
    total = input_cost + cached_cost + output_cost
    return CostEstimate(
        provider=prices.provider,
        model=prices.model,
        pricing_version=prices.version,
        input_cost_usd=input_cost,
        cached_input_cost_usd=cached_cost,
        output_cost_usd=output_cost,
        total_cost_usd=total,
    )


@dataclass(frozen=True, slots=True)
class ProviderReportedCost:
    """Authoritative provider-reported cost, when the provider exposes one."""

    amount_usd: Decimal | str
    source: str

    def __post_init__(self) -> None:
        parsed = _rate("amount_usd", self.amount_usd)
        if parsed is None:
            raise PricingError("amount_usd is required")
        if not isinstance(self.source, str) or not self.source.strip():
            raise PricingError("source is required")
        object.__setattr__(self, "amount_usd", parsed)


def resolve_cost(
    reported: ProviderReportedCost | None,
    estimate: CostEstimate | None,
) -> tuple[Decimal, Literal["provider_reported", "pricing_snapshot"]]:
    """Prefer provider-reported cost; otherwise require a valid estimate."""
    if reported is not None:
        return reported.amount_usd, "provider_reported"
    if estimate is not None:
        return estimate.total_cost_usd, "pricing_snapshot"
    raise PricingUnavailable("neither provider-reported cost nor a pricing estimate is available")
