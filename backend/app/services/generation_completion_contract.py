"""Recoverable ordering contract for output persistence and wallet settlement.

The caller must persist each stage using durable idempotency keys. Completion
is never inferred from a provider response alone: private object, media metadata,
and wallet settlement must all be durably acknowledged.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class CompletionStage(str, Enum):
    PROVIDER_CONFIRMED = "provider_confirmed"
    OUTPUT_VALIDATED = "output_validated"
    PRIVATE_OBJECT_STORED = "private_object_stored"
    MEDIA_ASSET_RECORDED = "media_asset_recorded"
    WALLET_SETTLED = "wallet_settled"
    JOB_SUCCEEDED = "job_succeeded"
    RECONCILIATION_REQUIRED = "reconciliation_required"


class GenerationCompletionError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class GenerationCompletion:
    owner_id: str
    job_id: str
    hold_id: str
    provider_job_id: str
    output_sha256: str
    storage_key: str
    media_asset_id: str
    settlement_key: str
    stage: CompletionStage
    provider_confirmed: bool
    wallet_settled: bool
    object_private: bool

    def __post_init__(self) -> None:
        for name in ("owner_id", "job_id", "hold_id", "provider_job_id",
                     "output_sha256", "storage_key", "media_asset_id", "settlement_key"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise GenerationCompletionError(f"{name} is required")
        if len(self.output_sha256) != 64 or any(c not in "0123456789abcdef" for c in self.output_sha256):
            raise GenerationCompletionError("output SHA-256 is invalid")
        if not self.storage_key.startswith(f"generated/{self.owner_id}/{self.job_id}/"):
            raise GenerationCompletionError("storage key is not scoped to this owner and job")
        if not self.object_private:
            raise GenerationCompletionError("generated output must remain private")
        if self.stage in {CompletionStage.MEDIA_ASSET_RECORDED, CompletionStage.WALLET_SETTLED, CompletionStage.JOB_SUCCEEDED} and not self.provider_confirmed:
            raise GenerationCompletionError("provider terminal result is not confirmed")
        if self.stage in {CompletionStage.WALLET_SETTLED, CompletionStage.JOB_SUCCEEDED} and not self.wallet_settled:
            raise GenerationCompletionError("wallet settlement is not durably confirmed")
        if self.stage is CompletionStage.JOB_SUCCEEDED and not self.media_asset_id:
            raise GenerationCompletionError("media asset is missing")
        if self.stage is CompletionStage.RECONCILIATION_REQUIRED and self.wallet_settled:
            raise GenerationCompletionError("ambiguous completion must not be marked settled")


@dataclass(frozen=True, slots=True)
class CompletionPlan:
    next_stage: CompletionStage
    idempotency_key: str
    retry_safe: bool
    mark_job_succeeded: bool


def plan_generation_completion(value: GenerationCompletion) -> CompletionPlan:
    """Return the next durable operation; never skip a prerequisite."""
    prefix = f"generation-completion:{value.job_id}"
    if value.stage is CompletionStage.RECONCILIATION_REQUIRED:
        return CompletionPlan(value.stage, f"{prefix}:reconcile", False, False)
    if not value.provider_confirmed:
        raise GenerationCompletionError("provider confirmation is required before completion")
    if value.stage is CompletionStage.PROVIDER_CONFIRMED:
        return CompletionPlan(CompletionStage.OUTPUT_VALIDATED, f"{prefix}:validate:{value.output_sha256}", True, False)
    if value.stage is CompletionStage.OUTPUT_VALIDATED:
        return CompletionPlan(CompletionStage.PRIVATE_OBJECT_STORED, f"{prefix}:store:{value.output_sha256}", True, False)
    if value.stage is CompletionStage.PRIVATE_OBJECT_STORED:
        return CompletionPlan(CompletionStage.MEDIA_ASSET_RECORDED, f"{prefix}:asset:{value.output_sha256}", True, False)
    if value.stage is CompletionStage.MEDIA_ASSET_RECORDED:
        return CompletionPlan(CompletionStage.WALLET_SETTLED, f"{prefix}:settle:{value.settlement_key}", True, False)
    if value.stage is CompletionStage.WALLET_SETTLED:
        return CompletionPlan(CompletionStage.JOB_SUCCEEDED, f"{prefix}:complete", True, True)
    if value.stage is CompletionStage.JOB_SUCCEEDED:
        return CompletionPlan(CompletionStage.JOB_SUCCEEDED, f"{prefix}:complete", True, True)
    raise GenerationCompletionError("unsupported completion stage")
