"""Authenticated encryption contract for private generation request payloads.

The caller supplies a dedicated 32-byte key from server-side secret storage.
No key is generated, persisted, logged, or exposed by this module.
"""
from __future__ import annotations

import base64
import json
import unicodedata
from dataclasses import dataclass
from typing import Any, Mapping

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class GenerationPayloadCryptoError(ValueError):
    """Encrypted generation payload is invalid or cannot be authenticated."""


@dataclass(frozen=True, slots=True)
class EncryptedGenerationPayload:
    version: int
    nonce: bytes
    ciphertext: bytes

    def __post_init__(self) -> None:
        if self.version != 1:
            raise GenerationPayloadCryptoError("unsupported payload encryption version")
        if not isinstance(self.nonce, bytes) or len(self.nonce) != 12:
            raise GenerationPayloadCryptoError("AES-GCM nonce must be 12 bytes")
        if not isinstance(self.ciphertext, bytes) or len(self.ciphertext) < 16:
            raise GenerationPayloadCryptoError("ciphertext is missing or truncated")


def decode_generation_payload_key(encoded_key: str) -> bytes:
    if not isinstance(encoded_key, str) or not encoded_key:
        raise GenerationPayloadCryptoError("generation payload encryption key is not configured")
    try:
        key = base64.b64decode(encoded_key, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise GenerationPayloadCryptoError("generation payload encryption key is invalid") from exc
    if len(key) != 32:
        raise GenerationPayloadCryptoError("generation payload encryption key must decode to 32 bytes")
    return key


def _identity_aad(*, job_id: str, owner_id: str, provider: str, model: str, modality: str) -> bytes:
    identity = {
        "version": 1,
        "job_id": job_id,
        "owner_id": owner_id,
        "provider": provider,
        "model": model,
        "modality": modality,
    }
    for name, value in identity.items():
        if name == "version":
            continue
        if not isinstance(value, str) or not value.strip() or value != value.strip():
            raise GenerationPayloadCryptoError(f"{name} must be a non-empty trimmed string")
    return json.dumps(identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _normalize_json(value: Any) -> Any:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_normalize_json(item) for item in value]
    if isinstance(value, tuple):
        return [_normalize_json(item) for item in value]
    if isinstance(value, dict):
        normalized: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise GenerationPayloadCryptoError("payload object keys must be strings")
            normalized_key = unicodedata.normalize("NFC", key)
            if normalized_key in normalized:
                raise GenerationPayloadCryptoError("payload has duplicate normalized keys")
            normalized[normalized_key] = _normalize_json(item)
        return normalized
    if value is None or isinstance(value, (bool, int, float)):
        if isinstance(value, float):
            import math
            if not math.isfinite(value):
                raise GenerationPayloadCryptoError("payload numbers must be finite")
        return value
    raise GenerationPayloadCryptoError("payload must contain JSON-compatible values")


def encrypt_generation_payload(
    payload: Mapping[str, Any],
    *,
    key: bytes,
    job_id: str,
    owner_id: str,
    provider: str,
    model: str,
    modality: str,
) -> EncryptedGenerationPayload:
    if not isinstance(key, bytes) or len(key) != 32:
        raise GenerationPayloadCryptoError("AES-256-GCM requires a 32-byte key")
    if not isinstance(payload, Mapping):
        raise GenerationPayloadCryptoError("payload must be a JSON object")
    aad = _identity_aad(job_id=job_id, owner_id=owner_id, provider=provider, model=model, modality=modality)
    try:
        cleartext = json.dumps(
            _normalize_json(dict(payload)), sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise GenerationPayloadCryptoError("payload is not valid JSON") from exc
    import secrets
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(key).encrypt(nonce, cleartext, aad)
    return EncryptedGenerationPayload(version=1, nonce=nonce, ciphertext=ciphertext)


def decrypt_generation_payload(
    encrypted: EncryptedGenerationPayload,
    *,
    key: bytes,
    job_id: str,
    owner_id: str,
    provider: str,
    model: str,
    modality: str,
) -> dict[str, Any]:
    if not isinstance(encrypted, EncryptedGenerationPayload):
        raise GenerationPayloadCryptoError("encrypted payload record is required")
    if not isinstance(key, bytes) or len(key) != 32:
        raise GenerationPayloadCryptoError("AES-256-GCM requires a 32-byte key")
    aad = _identity_aad(job_id=job_id, owner_id=owner_id, provider=provider, model=model, modality=modality)
    try:
        cleartext = AESGCM(key).decrypt(encrypted.nonce, encrypted.ciphertext, aad)
        result = json.loads(cleartext.decode("utf-8"))
    except (InvalidTag, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GenerationPayloadCryptoError("generation payload authentication failed") from exc
    if not isinstance(result, dict):
        raise GenerationPayloadCryptoError("decrypted generation payload must be an object")
    return result
