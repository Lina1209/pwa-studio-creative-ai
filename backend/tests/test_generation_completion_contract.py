from __future__ import annotations

import pytest

from app.services.generation_completion_contract import (
    CompletionStage, GenerationCompletion, GenerationCompletionError,
    plan_generation_completion,
)


def completion(stage, **changes):
    values = dict(
        owner_id="owner", job_id="job", hold_id="hold", provider_job_id="provider-job",
        output_sha256="a" * 64, storage_key="generated/owner/job/" + "a" * 64 + ".png",
        media_asset_id="asset", settlement_key="settle:job", stage=stage,
        provider_confirmed=True, wallet_settled=False, object_private=True,
    )
    values.update(changes)
    return GenerationCompletion(**values)


def test_completion_requires_private_storage_asset_and_settlement_in_order():
    expected = [
        (CompletionStage.PROVIDER_CONFIRMED, CompletionStage.OUTPUT_VALIDATED, False),
        (CompletionStage.OUTPUT_VALIDATED, CompletionStage.PRIVATE_OBJECT_STORED, False),
        (CompletionStage.PRIVATE_OBJECT_STORED, CompletionStage.MEDIA_ASSET_RECORDED, False),
        (CompletionStage.MEDIA_ASSET_RECORDED, CompletionStage.WALLET_SETTLED, False),
        (CompletionStage.WALLET_SETTLED, CompletionStage.JOB_SUCCEEDED, True),
    ]
    for current, next_stage, mark_succeeded in expected:
        item = completion(
            current,
            wallet_settled=current is CompletionStage.WALLET_SETTLED,
        )
        plan = plan_generation_completion(item)
        assert plan.next_stage is next_stage
        assert plan.mark_job_succeeded is mark_succeeded
        assert plan.retry_safe
        assert plan.idempotency_key


def test_unknown_outcome_never_settles_or_completes():
    plan = plan_generation_completion(completion(CompletionStage.RECONCILIATION_REQUIRED))
    assert plan.next_stage is CompletionStage.RECONCILIATION_REQUIRED
    assert not plan.mark_job_succeeded
    assert not plan.retry_safe


def test_cannot_complete_before_wallet_settlement():
    with pytest.raises(GenerationCompletionError, match="not durably confirmed"):
        completion(CompletionStage.WALLET_SETTLED)


def test_rejects_public_object_or_cross_owner_path():
    with pytest.raises(GenerationCompletionError, match="remain private"):
        completion(CompletionStage.PROVIDER_CONFIRMED, object_private=False)
    with pytest.raises(GenerationCompletionError, match="scoped"):
        completion(CompletionStage.PROVIDER_CONFIRMED, storage_key="generated/other/job/file.png")


def test_unconfirmed_provider_cannot_record_media_asset():
    with pytest.raises(GenerationCompletionError, match="not confirmed"):
        completion(CompletionStage.MEDIA_ASSET_RECORDED, provider_confirmed=False)
