from __future__ import annotations

import pytest

from app.services.generation_output_validation import (
    GenerationOutputValidationError,
    validate_provider_output,
)
from app.services.provider_adapter import ProviderOutput
from app.services.provider_contract import Modality


def test_valid_png_uses_server_generated_private_key() -> None:
    content = b"\x89PNG\r\n\x1a\n" + b"payload"
    result = validate_provider_output(
        ProviderOutput(content, "image/png", "../../public.png"),
        owner_id="owner_1", job_id="job_1", modality=Modality.IMAGE,
    )
    assert result.mime_type == "image/png"
    assert result.storage_key.startswith("generated/owner_1/job_1/")
    assert result.storage_key.endswith(".png")
    assert "../" not in result.storage_key
    assert result.sha256


@pytest.mark.parametrize(
    ("content", "mime", "modality"),
    [
        (b"not a png", "image/png", Modality.IMAGE),
        (b"\x89PNG\r\n\x1a\nfoo", "image/jpeg", Modality.IMAGE),
        (b"\x89PNG\r\n\x1a\nfoo", "image/png", Modality.VIDEO),
        (b"RIFF0000WEBPpayload", "image/png", Modality.IMAGE),
        (b"\x1a\x45\xdf\xa3webm", "video/mp4", Modality.VIDEO),
    ],
)
def test_rejects_signature_mime_or_modality_mismatch(content, mime, modality) -> None:
    with pytest.raises(GenerationOutputValidationError):
        validate_provider_output(
            ProviderOutput(content, mime), owner_id="owner", job_id="job",
            modality=modality,
        )


def test_rejects_path_injection_in_identity() -> None:
    with pytest.raises(GenerationOutputValidationError):
        validate_provider_output(
            ProviderOutput(b"\x89PNG\r\n\x1a\nfoo", "image/png"),
            owner_id="../someone", job_id="job", modality=Modality.IMAGE,
        )


def test_rejects_oversized_output(monkeypatch) -> None:
    import app.services.generation_output_validation as module
    monkeypatch.setattr(
        module, "_FORMATS",
        (module.OutputFormat("image/png", "png", frozenset({Modality.IMAGE}), 8, (b"\x89PNG\r\n\x1a\n",)),),
    )
    with pytest.raises(GenerationOutputValidationError, match="size limit"):
        validate_provider_output(
            ProviderOutput(b"\x89PNG\r\n\x1a\n123", "image/png"),
            owner_id="owner", job_id="job", modality=Modality.IMAGE,
        )
