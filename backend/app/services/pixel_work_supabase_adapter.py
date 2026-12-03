"""Narrow, fail-closed Pixel Work PostgREST RPC adapter.

The adapter is dormant by default. Its RPC contract is intentionally not
installed by this code change: a reviewed migration and isolated-staging trust
test are required before enabling the setting in any environment.
"""
from __future__ import annotations

import hashlib
import json
import logging
from unicodedata import normalize
from uuid import UUID, uuid5

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.auth import StudioUser
from app.services.pixel_work_payload_crypto import (
    PixelWorkPayloadCryptoError, encrypt_pixel_work_payload,
)
from app.services.supabase_rest import service_role_headers
from app.services.work_policy import WorkTaskKind

logger = logging.getLogger(__name__)
_TASK_NAMESPACE = UUID("4d8f2a9c-6d43-4c87-a9c5-6dcaed8b4102")


def _stable_task_id(requester_id: str, idempotency_key: str) -> str:
    return str(uuid5(_TASK_NAMESPACE, f"pixel_work:{requester_id}:{idempotency_key}"))


def _fingerprint(instruction: str, task_kind: WorkTaskKind) -> str:
    canonical = json.dumps(
        {"task_kind": task_kind.value, "instruction": normalize("NFC", instruction.strip())},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


class SupabasePixelWorkAdmissionAdapter:
    """Calls only the narrow admission/status RPCs; never invokes providers or workers."""

    def __init__(self, settings: Settings, *, timeout_seconds: float = 6.0):
        self._settings = settings
        self._timeout_seconds = timeout_seconds

    def _rpc(self, name: str, payload: dict):
        if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
            raise HTTPException(status_code=503, detail="Pixel Work admission persistence is unavailable.")
        url = self._settings.supabase_url.rstrip("/") + f"/rest/v1/rpc/{name}"
        headers = service_role_headers(self._settings.supabase_service_role_key, prefer=None)
        try:
            with httpx.Client(timeout=httpx.Timeout(self._timeout_seconds, connect=3.0)) as client:
                response = client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", "unavailable")
            logger.warning("Pixel Work RPC unavailable: function=%s error_type=%s status_code=%s",
                           name, type(exc).__name__, status_code)
            raise HTTPException(
                status_code=503,
                detail="Pixel Work admission persistence is unavailable; no provider task was started.",
            ) from exc

    @staticmethod
    def _result(value):
        if isinstance(value, list):
            if len(value) != 1:
                raise HTTPException(status_code=503, detail="Pixel Work returned an invalid admission response.")
            value = value[0]
        if not isinstance(value, dict):
            raise HTTPException(status_code=503, detail="Pixel Work returned an invalid admission response.")
        return value

    def admit(
        self, *, principal: StudioUser, instruction: str,
        task_kind: WorkTaskKind, idempotency_key: str,
    ) -> dict:
        if not self._settings.pixel_work_admission_enabled:
            raise HTTPException(status_code=503, detail="Pixel Work admission is disabled.")
        if type(principal) is not StudioUser:
            raise HTTPException(status_code=401, detail="A verified studio identity is required.")
        try:
            requester_id = str(UUID(principal.user_id))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=401, detail="A valid verified user identity is required.") from exc
        if not isinstance(task_kind, WorkTaskKind):
            raise HTTPException(status_code=422, detail="Unsupported Pixel Work task type.")
        if (not isinstance(instruction, str) or not instruction.strip()
                or len(instruction) > 20_000):
            raise HTTPException(status_code=422, detail="Pixel Work instruction is invalid.")
        if (not isinstance(idempotency_key, str) or idempotency_key != idempotency_key.strip()
                or not 8 <= len(idempotency_key) <= 128
                or any(ord(char) < 33 or ord(char) > 126 for char in idempotency_key)):
            raise HTTPException(status_code=400, detail="A valid Idempotency-Key header is required.")
        account_id = (self._settings.pixel_work_budget_account_id or "").strip()
        key = self._settings.pixel_work_payload_encryption_key
        key_id = (self._settings.pixel_work_payload_key_id or "").strip()
        if not account_id or not key or not key_id:
            raise HTTPException(status_code=503, detail="Pixel Work server configuration is incomplete.")
        task_id = _stable_task_id(requester_id, idempotency_key)
        fingerprint = _fingerprint(instruction, task_kind)
        try:
            encrypted_payload = encrypt_pixel_work_payload(
                {"instruction": instruction.strip(), "task_kind": task_kind.value},
                encoded_key=key, task_id=task_id, requester_id=requester_id,
                budget_account_id=account_id, key_id=key_id,
            )
        except PixelWorkPayloadCryptoError as exc:
            raise HTTPException(status_code=503, detail="Pixel Work payload encryption is unavailable.") from exc

        result = self._result(self._rpc("admit_pixel_work_task", {
            "p_task_id": task_id,
            "p_verified_requester_id": requester_id,
            "p_budget_account_id": account_id,
            "p_agent_key": "pixel_work",
            "p_task_kind": task_kind.value,
            "p_idempotency_key": idempotency_key,
            "p_request_fingerprint": fingerprint,
            "p_payload_envelope": encrypted_payload,
        }))
        outcome = result.get("outcome")
        returned_task_id = result.get("task_id")
        status = result.get("status")
        if returned_task_id != task_id:
            raise HTTPException(status_code=503, detail="Pixel Work returned an inconsistent task identity.")
        if outcome == "conflict":
            raise HTTPException(status_code=409, detail="Idempotency-Key was already used for a different request.")
        if outcome == "rejected":
            raise HTTPException(status_code=429, detail="Pixel Work studio budget or task quota limit was reached.")
        if outcome not in {"created", "duplicate"} or status not in {"queued", "pending"}:
            raise HTTPException(status_code=503, detail="Pixel Work did not confirm durable task admission.")
        return {"task_id": task_id, "status": status, "created": outcome == "created"}

    def get_task_status(self, *, principal: StudioUser, task_id: str) -> dict:
        if not self._settings.pixel_work_admission_enabled:
            raise HTTPException(status_code=503, detail="Pixel Work admission is disabled.")
        try:
            requester_id = str(UUID(principal.user_id))
            verified_task_id = str(UUID(task_id))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="Pixel Work task not found.") from exc
        result = self._result(self._rpc("get_pixel_work_task_status", {
            "p_task_id": verified_task_id,
            "p_verified_requester_id": requester_id,
        }))
        if result.get("found") is not True:
            raise HTTPException(status_code=404, detail="Pixel Work task not found.")
        if result.get("requested_by_user_id") != requester_id or result.get("task_id") != verified_task_id:
            # Fail closed if the database RPC ever returns a cross-owner or malformed row.
            raise HTTPException(status_code=404, detail="Pixel Work task not found.")
        status = result.get("status")
        task_kind = result.get("task_kind")
        if not isinstance(status, str) or not isinstance(task_kind, str):
            raise HTTPException(status_code=503, detail="Pixel Work returned an invalid task status.")
        return {"task_id": verified_task_id, "status": status, "task_kind": task_kind}
