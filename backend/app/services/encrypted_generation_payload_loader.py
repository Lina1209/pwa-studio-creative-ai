"""Trusted loader for encrypted generation payload records.

The fetcher must be backed by a service-role-only RPC. This module never reads
plaintext from the outbox, never logs decrypted content, and fails closed when
metadata, ciphertext, key material, or identity binding is incomplete.
"""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass
from typing import Callable, Mapping, Protocol

from app.services.generation_outbox_worker import GenerationJobEnvelope
from app.services.generation_payload_crypto import (
    EncryptedGenerationPayload,
    GenerationPayloadCryptoError,
    decode_generation_payload_key,
    decrypt_generation_payload,
)
from app.services.provider_adapter import ProviderRequest
from app.services.provider_contract import Modality


class GenerationPayloadLoadError(RuntimeError):
    """An encrypted generation payload could not be safely loaded."""


@dataclass(frozen=True, slots=True)
class EncryptedGenerationPayloadRecord:
    job_id: str
    owner_id: str
    provider: str
    model: str
    modality: str
    encryption_version: int
    nonce_b64: str
    ciphertext_b64: str


class EncryptedGenerationPayloadFetcher(Protocol):
    def __call__(self, job_id: str) -> EncryptedGenerationPayloadRecord: ...


class EncryptedGenerationPayloadLoader:
    """Decrypt a server-fetched record and construct the provider request."""

    def __init__(
        self,
        *,
        encoded_key: str,
        fetch_record: EncryptedGenerationPayloadFetcher,
    ) -> None:
        if not callable(fetch_record):
            raise ValueError("a trusted encrypted payload fetcher is required")
        try:
            self._key = decode_generation_payload_key(encoded_key)
        except GenerationPayloadCryptoError as exc:
            raise GenerationPayloadLoadError("generation payload encryption is unavailable") from exc
        self._fetch_record = fetch_record

    @staticmethod
    def _decode_binary(value: str, field: str) -> bytes:
        if not isinstance(value, str) or not value:
            raise GenerationPayloadLoadError(f"encrypted payload {field} is missing")
        try:
            return base64.b64decode(value, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise GenerationPayloadLoadError(f"encrypted payload {field} is invalid") from exc

    def __call__(self, job_id: str) -> GenerationJobEnvelope:
        if not isinstance(job_id, str) or not job_id.strip():
            raise GenerationPayloadLoadError("generation job identity is required")
        try:
            record = self._fetch_record(job_id)
            if not isinstance(record, EncryptedGenerationPayloadRecord):
                raise GenerationPayloadLoadError("encrypted payload record is unavailable")
            if record.job_id != job_id:
                raise GenerationPayloadLoadError("encrypted payload job identity mismatch")
            try:
                modality = Modality(record.modality)
            except (TypeError, ValueError) as exc:
                raise GenerationPayloadLoadError("encrypted payload modality is unsupported") from exc
            encrypted = EncryptedGenerationPayload(
                version=record.encryption_version,
                nonce=self._decode_binary(record.nonce_b64, "nonce"),
                ciphertext=self._decode_binary(record.ciphertext_b64, "ciphertext"),
            )
            payload = decrypt_generation_payload(
                encrypted,
                key=self._key,
                job_id=record.job_id,
                owner_id=record.owner_id,
                provider=record.provider,
                model=record.model,
                modality=record.modality,
            )
            request_id = payload.get("request_id")
            prompt = payload.get("prompt")
            parameters = payload.get("parameters", {})
            if not isinstance(request_id, str) or not request_id.strip():
                raise GenerationPayloadLoadError("encrypted payload request id is missing")
            if not isinstance(prompt, str) or not prompt.strip():
                raise GenerationPayloadLoadError("encrypted payload prompt is missing")
            if not isinstance(parameters, Mapping):
                raise GenerationPayloadLoadError("encrypted payload parameters must be an object")
            request = ProviderRequest(
                request_id=request_id,
                modality=modality,
                model=record.model,
                prompt=prompt,
                parameters=dict(parameters),
            )
            return GenerationJobEnvelope(
                job_id=record.job_id,
                provider=record.provider,
                model=record.model,
                request=request,
            )
        except GenerationPayloadLoadError:
            raise
        except (GenerationPayloadCryptoError, ValueError, TypeError, KeyError) as exc:
            raise GenerationPayloadLoadError("encrypted generation payload validation failed") from exc
        except Exception as exc:
            # Fetcher transport failures are intentionally normalized; no payload
            # data, database details, or credentials escape this boundary.
            raise GenerationPayloadLoadError("encrypted generation payload fetch failed") from exc
