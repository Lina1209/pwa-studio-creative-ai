from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.customer_tariff_catalog import TariffSnapshot, TariffUnitRate
from app.services.generation_settlement_contract import (
    GenerationSettlementError,
    SettlementInput,
    calculate_generation_settlement,
    settlement_replay_matches,
)
from app.services.provider_contract import UsageMeasurement, UsageUnit


@pytest.fixture
def tariff() -> TariffSnapshot:
    return TariffSnapshot(
        tariff_id="test-tariff", version=1, effective_from="2026-12-03T00:00:00Z",
        rates=(TariffUnitRate(UsageUnit.IMAGES, Decimal("0.01"), 2),),
    )


def make_input(tariff, *, status="succeeded", usage=None, estimated=False, confirmed=True, held=10):
    return SettlementInput(
        owner_id="owner", job_id="job", hold_id="hold", settlement_key="settle:job:v1",
        held_credits=held,
        usage=usage or UsageMeasurement({UsageUnit.IMAGES: 3}, "provider_report"),
        tariff=tariff, provider_job_id="provider-job", provider_status=status,
        provider_confirmed=confirmed,
    )


def test_success_captures_exact_actual_usage_and_snapshots_provider_cost(tariff) -> None:
    result = calculate_generation_settlement(make_input(tariff))
    assert result.outcome == "capture"
    assert result.actual_credits == 6
    assert result.held_credits == 10
    assert result.provider_cost_micro_usd == 30_000
    assert result.tariff_version == 1


def test_failed_no_usage_releases_only_after_provider_confirmation(tariff) -> None:
    usage = UsageMeasurement({UsageUnit.IMAGES: 0}, "provider_report")
    result = calculate_generation_settlement(make_input(tariff, status="failed", usage=usage))
    assert result.outcome == "release"
    assert result.actual_credits == 0


def test_unknown_or_unconfirmed_provider_outcome_never_settles(tariff) -> None:
    with pytest.raises(GenerationSettlementError, match="not confirmed"):
        calculate_generation_settlement(make_input(tariff, confirmed=False))


def test_estimated_usage_cannot_finalize_charge(tariff) -> None:
    usage = UsageMeasurement({UsageUnit.IMAGES: 3}, "estimate", is_estimated=True)
    with pytest.raises(GenerationSettlementError, match="estimated"):
        calculate_generation_settlement(make_input(tariff, usage=usage))


def test_actual_usage_above_hold_fails_closed(tariff) -> None:
    with pytest.raises(GenerationSettlementError, match="exceeds reserved"):
        calculate_generation_settlement(make_input(tariff, held=5))


def test_failure_with_billable_usage_requires_reconciliation(tariff) -> None:
    with pytest.raises(GenerationSettlementError, match="billable usage"):
        calculate_generation_settlement(make_input(tariff, status="failed"))


def test_settlement_replay_requires_exact_match(tariff) -> None:
    first = calculate_generation_settlement(make_input(tariff))
    assert settlement_replay_matches(first, first)
    assert not settlement_replay_matches(first, None)
    changed = calculate_generation_settlement(make_input(tariff, held=11))
    with pytest.raises(GenerationSettlementError, match="replay differs"):
        settlement_replay_matches(changed, first)
