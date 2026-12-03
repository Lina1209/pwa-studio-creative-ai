"""Validate provider result bytes before any private media-storage write.

The validator trusts detected file signatures, not provider filenames or MIME
headers. It returns a deterministic owner/job-scoped object key and never
creates a public URL or performs storage/network operations.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Mapping

from app.services.provider_adapter import ProviderOutput
from app.services.provider_contract import Modality


class GenerationOutputValidationError(ValueError):
    """Provider output is malformed, unsafe, unsupported, or over its size cap."""


@dataclass(frozen=True, slots=True)
class OutputFormat:
    mime_type: str
    extension: str
    modalities: frozenset[Modality]
    max_bytes: int
    signatures: tuple[bytes, ...]


_FORMATS: tuple[OutputFormat, ...] = (
    OutputFormat("image/png", "png", frozenset({Modality.IMAGE}), 25 * 1024 * 1024, (b"\x89PNG\r\n\x1a\n",)),
    OutputFormat("image/jpeg", "jpg", frozenset({Modality.IMAGE}), 25 * 1024 * 1024, (b"\xff\xd8\xff",)),
    OutputFormat("image/gif", "gif", frozenset({Modality.IMAGE}), 25 * 1024 * 1024, (b"GIF87a", b"GIF89a")),
    OutputFormat("image/webp", "webp", frozenset({Modality.IMAGE}), 25 * 1024 * 1024, (b"RIFF",)),
    OutputFormat("audio/mpeg", "mp3", frozenset({Modality.AUDIO, Modality.SPEECH, Modality.MUSIC}), 100 * 1024 * 1024, (b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")),
    OutputFormat("audio/wav", "wav", frozenset({Modality.AUDIO, Modality.SPEECH, Modality.MUSIC}), 100 * 1024 * 1024, (b"RIFF",)),
    OutputFormat("audio/ogg", "ogg", frozenset({Modality.AUDIO, Modality.SPEECH, Modality.MUSIC}), 100 * 1024 * 1024, (b"OggS",)),
    OutputFormat("audio/flac", "flac", frozenset({Modality.AUDIO, Modality.SPEECH, Modality.MUSIC}), 100 * 1024 * 1024, (b"fLaC",)),
    OutputFormat("video/mp4", "mp4", frozenset({Modality.VIDEO}), 500 * 1024 * 1024, (b"ftyp",)),
    OutputFormat("video/webm", "webm", frozenset({Modality.VIDEO}), 500 * 1024 * 1024, (b"\x1a\x45\xdf\xa3",)),
    OutputFormat("model/gltf-binary", "glb", frozenset({Modality.MODEL_3D}), 100 * 1024 * 1024, (b"glTF",)),
)

_MIME_ALIASES: Mapping[str, str] = {
    "image/jpg": "image/jpeg",
    "audio/x-wav": "audio/wav",
    "audio/wave": "audio/wav",
    "audio/mp3": "audio/mpeg",
    "video/x-m4v": "video/mp4",
}


@dataclass(frozen=True, slots=True)
class ValidatedGenerationOutput:
    owner_id: str
    job_id: str
    modality: Modality
    mime_type: str
    extension: str
    size_bytes: int
    sha256: str
    storage_key: str


def _detect_format(content: bytes) -> OutputFormat:
    for item in _FORMATS:
        if item.mime_type == "image/webp":
            if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
                return item
            continue
        if item.mime_type == "audio/wav":
            if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WAVE":
                return item
            continue
        if item.mime_type == "video/mp4":
            if len(content) >= 12 and content[4:8] == b"ftyp":
                return item
            continue
        if any(content.startswith(signature) for signature in item.signatures):
            return item
    raise GenerationOutputValidationError("provider output signature is unsupported")


def validate_provider_output(
    output: ProviderOutput,
    *,
    owner_id: str,
    job_id: str,
    modality: Modality,
) -> ValidatedGenerationOutput:
    if not isinstance(output, ProviderOutput):
        raise GenerationOutputValidationError("provider output is required")
    for name, value in (("owner_id", owner_id), ("job_id", job_id)):
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise GenerationOutputValidationError(f"{name} is invalid")
        if len(value) > 128 or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
            raise GenerationOutputValidationError(f"{name} contains unsupported characters")
    if not isinstance(modality, Modality):
        raise GenerationOutputValidationError("modality is unsupported")

    content = output.content
    detected = _detect_format(content)
    if modality not in detected.modalities:
        raise GenerationOutputValidationError("file signature does not match generation modality")
    declared = _MIME_ALIASES.get(output.mime_type.strip().lower(), output.mime_type.strip().lower())
    if declared != detected.mime_type:
        raise GenerationOutputValidationError("declared MIME type does not match file signature")
    if len(content) > detected.max_bytes:
        raise GenerationOutputValidationError("provider output exceeds the modality size limit")

    digest = hashlib.sha256(content).hexdigest()
    key = f"generated/{owner_id}/{job_id}/{digest}.{detected.extension}"
    return ValidatedGenerationOutput(
        owner_id=owner_id,
        job_id=job_id,
        modality=modality,
        mime_type=detected.mime_type,
        extension=detected.extension,
        size_bytes=len(content),
        sha256=digest,
        storage_key=key,
    )
