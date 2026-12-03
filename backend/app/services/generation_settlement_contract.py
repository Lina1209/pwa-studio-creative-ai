"""Fail-closed calculation and replay contract for generation settlement.

This is a pure domain layer. It does not call Supabase, mutate wallets, infer
prices, or release credits for ambiguous outcomes. A trusted repository must
persist the immutable settlement and wallet capture/release in one transaction.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json

from app.services.customer_tariff_catalog import TariffSnapshot, quote_customer_tariff
from app.services.provider_contract import UsageMeasurement


class GenerationSettlementError(ValueError):
    """A settlement is incomplete, unsafe, or inconsistent with the reserved hold."""


@dataclass(frozen=True, slots=True)
class SettlementInput:
    owner_id: str
    job_id: str
    hold_id: str
    settlement_key: str
    held_credits: int
    usage: UsageMeasurement
    tariff: TariffSnapshot
    provider_job_id: str
    provider_status: str
    provider_confirmed: bool

    def __post_init__(self) -> None:
        for name in ("owner_id", "job_id", "hold_id", "settlement_key", "provider_job_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise GenerationSettlementError(f"{name} is required")
        if isinstance(self.held_credits, bool) or not isinstance(self.held_credits, int) or self.held_credits < 0:
            raise GenerationSettlementError("held_credits must be a non-negative integer")
        if self.provider_status not in {"succeeded", "failed", "cancelled"}:
            raise GenerationSettlementError("provider status must be terminal")
        if not isinstance(self.provider_confirmed, bool):
            raise GenerationSettlementError("provider confirmation flag must be boolean")


@dataclass(frozen=True, slots=True)
class GenerationSettlement:
    owner_id: str
    job_id: str
    hold_id: str
    settlement_key: str
    outcome: str
    actual_credits: int
    held_credits: int
    provider_cost_micro_usd: int
    usage_digest: str
    tariff_id: str
    tariff_version: int
    provider_job_id: str


def calculate_generation_settlement(value: SettlementInput) -> GenerationSettlement:
    if not value.provider_confirmed:
        raise GenerationSettlementError("provider terminal outcome is not confirmed")
    if value.usage.is_estimated:
        raise GenerationSettlementError("estimated usage cannot finalize a customer charge")

    usage_payload = {
        "source": value.usage.source,
        "values": sorted((unit.value, quantity) for unit, quantity in value.usage.values.items()),
    }
    usage_digest = hashlib.sha256(
        json.dumps(usage_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    if value.provider_status == "succeeded":
        quote = quote_customer_tariff(
            quote_id=value.settlement_key,
            request_fingerprint=usage_digest,
            usage=value.usage,
            snapshot=value.tariff,
        )
        actual = quote.customer_credits
        if actual > value.held_credits:
            raise GenerationSettlementError("actual usage exceeds reserved credits; manual top-up/reconciliation required")
        outcome = "capture"
        provider_cost = quote.provider_cost_micro_usd
    else:
        # A failed/cancelled provider job is releasable only after a provider
        # confirms that it incurred no billable usage. Non-zero usage must be
        # settled through the success/capture path, never silently refunded.
        if any(quantity > 0 for quantity in value.usage.values.values()):
            raise GenerationSettlementError("terminal failure with billable usage requires manual reconciliation")
        actual = 0
        provider_cost = 0
        outcome = "release"

    return GenerationSettlement(
        owner_id=value.owner_id,
        job_id=value.job_id,
        hold_id=value.hold_id,
        settlement_key=value.settlement_key,
        outcome=outcome,
        actual_credits=actual,
        held_credits=value.held_credits,
        provider_cost_micro_usd=provider_cost,
        usage_digest=usage_digest,
        tariff_id=value.tariff.tariff_id,
        tariff_version=value.tariff.version,
        provider_job_id=value.provider_job_id,
    )


def settlement_replay_matches(
    incoming: GenerationSettlement,
    existing: GenerationSettlement | None,
) -> bool:
    """Exact replay is safe; key reuse with changed identity, usage or price fails."""
    if existing is None:
        return False
    if incoming != existing:
        raise GenerationSettlementError("settlement key replay differs from the persisted immutable settlement")
    return True
