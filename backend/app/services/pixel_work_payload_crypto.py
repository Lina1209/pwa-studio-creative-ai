"""Authenticated encryption for private Pixel Work task instructions.

The plaintext instruction is never sent to PostgREST. Ciphertext is bound to
the task, verified requester, and studio budget account using AES-256-GCM AAD.
"""
from __future__ import annotations

import base64
import json
import unicodedata
from typing import Any, Mapping
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag


class PixelWorkPayloadCryptoError(ValueError):
    pass


def _key(value: str) -> bytes:
    try:
        decoded = base64.b64decode(value, validate=True)
    except (ValueError, base64.binascii.Error) as exc:
        raise PixelWorkPayloadCryptoError("Pixel Work encryption key is invalid") from exc
    if len(decoded) != 32:
        raise PixelWorkPayloadCryptoError("Pixel Work encryption key must decode to 32 bytes")
    return decoded


def _aad(*, task_id: str, requester_id: str, budget_account_id: str, key_id: str) -> bytes:
    fields = (task_id, requester_id, budget_account_id, key_id)
    if any(not isinstance(item, str) or not item.strip() or item != item.strip() for item in fields):
        raise PixelWorkPayloadCryptoError("Pixel Work payload identity fields are invalid")
    return json.dumps(
        {"version": 1, "task_id": task_id, "requested_by_user_id": requester_id,
         "budget_account_id": budget_account_id, "key_id": key_id},
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")


def _normalize(value: Any) -> Any:
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_normalize(item) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise PixelWorkPayloadCryptoError("Payload keys must be strings")
            normalized_key = unicodedata.normalize("NFC", key)
            if normalized_key in result:
                raise PixelWorkPayloadCryptoError("Duplicate normalized payload key")
            result[normalized_key] = _normalize(item)
        return result
    if value is None or isinstance(value, (bool, int, float)):
        return value
    raise PixelWorkPayloadCryptoError("Payload must be JSON-compatible")


def encrypt_pixel_work_payload(
    payload: Mapping[str, Any], *, encoded_key: str, task_id: str,
    requester_id: str, budget_account_id: str, key_id: str,
) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise PixelWorkPayloadCryptoError("Payload must be an object")
    key = _key(encoded_key)
    aad = _aad(task_id=task_id, requester_id=requester_id,
               budget_account_id=budget_account_id, key_id=key_id)
    cleartext = json.dumps(_normalize(dict(payload)), sort_keys=True,
                           separators=(",", ":"), ensure_ascii=False,
                           allow_nan=False).encode("utf-8")
    import secrets
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(key).encrypt(nonce, cleartext, aad)
    return {"version": 1, "key_id": key_id,
            "nonce": base64.b64encode(nonce).decode("ascii"),
            "ciphertext": base64.b64encode(ciphertext).decode("ascii")}


def decrypt_pixel_work_payload(
    envelope: Mapping[str, Any], *, encoded_key: str, task_id: str,
    requester_id: str, budget_account_id: str,
) -> dict[str, Any]:
    if not isinstance(envelope, Mapping) or envelope.get("version") != 1:
        raise PixelWorkPayloadCryptoError("Unsupported Pixel Work payload envelope")
    key_id = envelope.get("key_id")
    if not isinstance(key_id, str) or not key_id:
        raise PixelWorkPayloadCryptoError("Pixel Work key identifier is missing")
    try:
        nonce = base64.b64decode(envelope["nonce"], validate=True)
        ciphertext = base64.b64decode(envelope["ciphertext"], validate=True)
        cleartext = AESGCM(_key(encoded_key)).decrypt(
            nonce, ciphertext,
            _aad(task_id=task_id, requester_id=requester_id,
                 budget_account_id=budget_account_id, key_id=key_id),
        )
        result = json.loads(cleartext.decode("utf-8"))
    except (KeyError, ValueError, TypeError, InvalidTag, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise PixelWorkPayloadCryptoError("Pixel Work payload authentication failed") from exc
    if not isinstance(result, dict):
        raise PixelWorkPayloadCryptoError("Decrypted Pixel Work payload must be an object")
    return result
