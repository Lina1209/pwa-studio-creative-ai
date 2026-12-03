"""Orchestrate validated output writes to private storage and media metadata.

All side effects are injected. This module never creates public URLs, deletes
objects, changes bucket policy, or marks a generation job successful. The caller
must keep the job in COLLECTING until both storage and metadata are durable.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.services.generation_output_validation import (
    ValidatedGenerationOutput, validate_provider_output,
)
from app.services.provider_adapter import ProviderOutput
from app.services.provider_contract import Modality


class GenerationOutputPersistenceError(RuntimeError):
    """Private output could not be durably stored and indexed."""


@dataclass(frozen=True, slots=True)
class PrivateStorageReceipt:
    storage_key: str
    sha256: str
    size_bytes: int
    mime_type: str


class PrivateGenerationObjectStore(Protocol):
    def put_private(
        self, *, storage_key: str, content: bytes, mime_type: str,
        idempotency_key: str,
    ) -> PrivateStorageReceipt:
        """Create or return the exact existing private object for this key."""


class GenerationMediaAssetRepository(Protocol):
    def record_generated_asset(
        self, *, owner_id: str, job_id: str, storage_key: str,
        sha256: str, size_bytes: int, mime_type: str, modality: str,
        idempotency_key: str,
    ) -> str:
        """Insert or return the exact existing media asset; changed replay conflicts."""


@dataclass(frozen=True, slots=True)
class PersistedGenerationOutput:
    validated: ValidatedGenerationOutput
    media_asset_id: str


def persist_generation_output(
    output: ProviderOutput,
    *,
    owner_id: str,
    job_id: str,
    modality: Modality,
    storage: PrivateGenerationObjectStore,
    media_assets: GenerationMediaAssetRepository,
) -> PersistedGenerationOutput:
    validated = validate_provider_output(
        output, owner_id=owner_id, job_id=job_id, modality=modality,
    )
    key = f"generation-output:{job_id}:{validated.sha256}"
    try:
        receipt = storage.put_private(
            storage_key=validated.storage_key,
            content=output.content,
            mime_type=validated.mime_type,
            idempotency_key=key,
        )
    except Exception as exc:
        raise GenerationOutputPersistenceError("private generation output upload failed") from exc

    if not isinstance(receipt, PrivateStorageReceipt) or (
        receipt.storage_key != validated.storage_key
        or receipt.sha256 != validated.sha256
        or receipt.size_bytes != validated.size_bytes
        or receipt.mime_type != validated.mime_type
    ):
        raise GenerationOutputPersistenceError("private storage receipt does not match validated output")

    try:
        asset_id = media_assets.record_generated_asset(
            owner_id=owner_id, job_id=job_id,
            storage_key=validated.storage_key, sha256=validated.sha256,
            size_bytes=validated.size_bytes, mime_type=validated.mime_type,
            modality=modality.value, idempotency_key=key,
        )
    except Exception as exc:
        # The private object may now exist. Do not delete it here: a retry must
        # be able to adopt the exact object. A separate orphan sweeper can act
        # only after a retention window and an authoritative DB lookup.
        raise GenerationOutputPersistenceError("media asset metadata persistence failed") from exc
    if not isinstance(asset_id, str) or not asset_id.strip():
        raise GenerationOutputPersistenceError("media asset repository returned an invalid identifier")
    return PersistedGenerationOutput(validated=validated, media_asset_id=asset_id)
