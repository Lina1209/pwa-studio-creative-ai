from __future__ import annotations

import pytest

from app.services.generation_output_persistence import (
    GenerationOutputPersistenceError,
    PrivateStorageReceipt,
    persist_generation_output,
)
from app.services.provider_adapter import ProviderOutput
from app.services.provider_contract import Modality


class FakeStorage:
    def __init__(self):
        self.calls = []
        self.receipt_override = None
        self.fail = False

    def put_private(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("internal transport detail")
        return self.receipt_override or PrivateStorageReceipt(
            storage_key=kwargs["storage_key"],
            sha256=__import__("hashlib").sha256(kwargs["content"]).hexdigest(),
            size_bytes=len(kwargs["content"]),
            mime_type=kwargs["mime_type"],
        )


class FakeAssets:
    def __init__(self):
        self.calls = []
        self.fail = False

    def record_generated_asset(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("database detail")
        return "asset_123"


def png():
    return ProviderOutput(b"\x89PNG\r\n\x1a\ncontent", "image/png", "untrusted.png")


def test_uploads_private_object_before_recording_asset() -> None:
    storage, assets = FakeStorage(), FakeAssets()
    result = persist_generation_output(
        png(), owner_id="owner", job_id="job", modality=Modality.IMAGE,
        storage=storage, media_assets=assets,
    )
    assert result.media_asset_id == "asset_123"
    assert len(storage.calls) == len(assets.calls) == 1
    assert storage.calls[0]["storage_key"] == assets.calls[0]["storage_key"]
    assert storage.calls[0]["idempotency_key"] == assets.calls[0]["idempotency_key"]


def test_storage_failure_does_not_write_media_metadata() -> None:
    storage, assets = FakeStorage(), FakeAssets()
    storage.fail = True
    with pytest.raises(GenerationOutputPersistenceError, match="upload failed"):
        persist_generation_output(
            png(), owner_id="owner", job_id="job", modality=Modality.IMAGE,
            storage=storage, media_assets=assets,
        )
    assert assets.calls == []


def test_metadata_failure_keeps_private_object_for_safe_retry() -> None:
    storage, assets = FakeStorage(), FakeAssets()
    assets.fail = True
    with pytest.raises(GenerationOutputPersistenceError, match="metadata persistence failed"):
        persist_generation_output(
            png(), owner_id="owner", job_id="job", modality=Modality.IMAGE,
            storage=storage, media_assets=assets,
        )
    assert len(storage.calls) == 1
    assert len(assets.calls) == 1


def test_rejects_mismatched_storage_receipt_before_metadata_write() -> None:
    storage, assets = FakeStorage(), FakeAssets()
    storage.receipt_override = PrivateStorageReceipt(
        storage_key="wrong/path", sha256="0" * 64, size_bytes=1, mime_type="image/png",
    )
    with pytest.raises(GenerationOutputPersistenceError, match="receipt"):
        persist_generation_output(
            png(), owner_id="owner", job_id="job", modality=Modality.IMAGE,
            storage=storage, media_assets=assets,
        )
    assert assets.calls == []
