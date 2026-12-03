"""Integer-only studio credit wallet contracts.

This module is provider- and persistence-free. All balances are expressed in
microcredits (1 studio credit = 1,000,000 microcredits); no floating point is used.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation, ROUND_CEILING


class WalletError(ValueError):
    pass


class WalletInsufficientFunds(WalletError):
    pass


class WalletConflict(WalletError):
    pass


def _integer(name: str, value: int, *, minimum: int = 0) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise WalletError(f"{name} must be an integer >= {minimum}")


def _rate(name: str, value: Decimal | str | int) -> Decimal:
    if isinstance(value, (float, bool)):
        raise WalletError(f"{name} must not use floating-point or boolean values")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise WalletError(f"{name} must be a finite non-negative decimal") from None
    if not parsed.is_finite() or parsed < 0:
        raise WalletError(f"{name} must be a finite non-negative decimal")
    return parsed


@dataclass(frozen=True, slots=True)
class CreditPriceSnapshot:
    provider: str
    model: str
    version: str
    input_credits_per_million: Decimal | str | int
    output_credits_per_million: Decimal | str | int
    cached_input_credits_per_million: Decimal | str | int | None = None

    def __post_init__(self) -> None:
        for field in ("provider", "model", "version"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise WalletError(f"{field} must be a non-empty trimmed string")
        for field in ("input_credits_per_million", "output_credits_per_million",
                      "cached_input_credits_per_million"):
            value = getattr(self, field)
            if value is not None:
                object.__setattr__(self, field, _rate(field, value))


@dataclass(frozen=True, slots=True)
class CreditUsage:
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int = 0

    def __post_init__(self) -> None:
        _integer("input_tokens", self.input_tokens)
        _integer("output_tokens", self.output_tokens)
        _integer("cached_input_tokens", self.cached_input_tokens)
        if self.cached_input_tokens > self.input_tokens:
            raise WalletError("cached_input_tokens cannot exceed input_tokens")


@dataclass(frozen=True, slots=True)
class CreditCharge:
    pricing_version: str
    charge_microcredits: int


def quote_credit_charge(usage: CreditUsage, snapshot: CreditPriceSnapshot) -> CreditCharge:
    """Calculate actual charge; round upward to the smallest wallet unit."""
    if usage.cached_input_tokens and snapshot.cached_input_credits_per_million is None:
        raise WalletError("cached-input credit price is missing")
    uncached = usage.input_tokens - usage.cached_input_tokens
    cached_rate = snapshot.cached_input_credits_per_million or Decimal(0)
    credits = (
        Decimal(uncached) * snapshot.input_credits_per_million
        + Decimal(usage.cached_input_tokens) * cached_rate
        + Decimal(usage.output_tokens) * snapshot.output_credits_per_million
    ) / Decimal(1_000_000)
    micros = int((credits * Decimal(1_000_000)).to_integral_value(rounding=ROUND_CEILING))
    return CreditCharge(snapshot.version, micros)


@dataclass(frozen=True, slots=True)
class WalletBalance:
    available_microcredits: int
    held_microcredits: int = 0
    spent_microcredits: int = 0

    def __post_init__(self) -> None:
        _integer("available_microcredits", self.available_microcredits)
        _integer("held_microcredits", self.held_microcredits)
        _integer("spent_microcredits", self.spent_microcredits)


@dataclass(frozen=True, slots=True)
class CreditHold:
    reservation_id: str
    held_microcredits: int
    pricing_version: str
    status: str = "held"
    charged_microcredits: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.reservation_id, str) or not self.reservation_id.strip():
            raise WalletError("reservation_id is required")
        _integer("held_microcredits", self.held_microcredits, minimum=1)
        _integer("charged_microcredits", self.charged_microcredits)
        if self.charged_microcredits > self.held_microcredits:
            raise WalletError("charged amount cannot exceed held amount")
        if not isinstance(self.pricing_version, str) or not self.pricing_version.strip():
            raise WalletError("pricing_version is required")
        if self.status not in {"held", "settled", "released", "unknown_outcome"}:
            raise WalletError("invalid credit hold status")


def reserve_credits(balance: WalletBalance, reservation_id: str, amount: int,
                    pricing_version: str) -> tuple[WalletBalance, CreditHold]:
    _integer("amount", amount, minimum=1)
    if amount > balance.available_microcredits:
        raise WalletInsufficientFunds("insufficient studio credits")
    hold = CreditHold(reservation_id, amount, pricing_version)
    return (replace(balance,
                    available_microcredits=balance.available_microcredits - amount,
                    held_microcredits=balance.held_microcredits + amount), hold)


def settle_credits(balance: WalletBalance, hold: CreditHold,
                   actual_charge: int) -> tuple[WalletBalance, CreditHold]:
    _integer("actual_charge", actual_charge)
    if hold.status == "settled" and hold.charged_microcredits == actual_charge:
        return balance, hold
    if hold.status != "held":
        raise WalletConflict("credit hold is not settleable")
    if actual_charge > hold.held_microcredits:
        raise WalletConflict("actual charge exceeds reserved credits")
    unused = hold.held_microcredits - actual_charge
    return (
        replace(balance,
                available_microcredits=balance.available_microcredits + unused,
                held_microcredits=balance.held_microcredits - hold.held_microcredits,
                spent_microcredits=balance.spent_microcredits + actual_charge),
        replace(hold, status="settled", charged_microcredits=actual_charge),
    )


def release_failed_credits(balance: WalletBalance, hold: CreditHold,
                           *, confirmed_no_provider_charge: bool) -> tuple[WalletBalance, CreditHold]:
    if not confirmed_no_provider_charge:
        raise WalletConflict("credits can only be released after confirmed no-charge failure")
    if hold.status == "released":
        return balance, hold
    if hold.status != "held":
        raise WalletConflict("credit hold is not releasable")
    return (
        replace(balance,
                available_microcredits=balance.available_microcredits + hold.held_microcredits,
                held_microcredits=balance.held_microcredits - hold.held_microcredits),
        replace(hold, status="released"),
    )


def retain_unknown_outcome(hold: CreditHold) -> CreditHold:
    if hold.status == "unknown_outcome":
        return hold
    if hold.status != "held":
        raise WalletConflict("only a held reservation can become unknown")
    return replace(hold, status="unknown_outcome")
