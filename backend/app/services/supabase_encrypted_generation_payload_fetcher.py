"""Service-role fetcher for encrypted generation payload records."""
from __future__ import annotations

from typing import Callable

import httpx

from app.core.config import Settings
from app.services.encrypted_generation_payload_loader import (
    EncryptedGenerationPayloadRecord,
    GenerationPayloadLoadError,
)
from app.services.supabase_rest import service_role_headers


class SupabaseEncryptedGenerationPayloadFetcher:
    """Fetch ciphertext through the narrow service-role-only RPC."""

    def __init__(
        self,
        settings: Settings,
        *,
        timeout_seconds: float = 5.0,
        rpc_call: Callable[[str, dict], object] | None = None,
    ) -> None:
        self._settings = settings
        self._timeout_seconds = timeout_seconds
        self._rpc_call = rpc_call

    def __call__(self, job_id: str) -> EncryptedGenerationPayloadRecord:
        if not isinstance(job_id, str) or not job_id.strip():
            raise GenerationPayloadLoadError("generation job identity is required")
        payload = {"p_job_id": job_id}
        try:
            if self._rpc_call is not None:
                result = self._rpc_call("fetch_generation_job_encrypted_payload", payload)
            else:
                if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
                    raise GenerationPayloadLoadError("encrypted payload fetch is not configured")
                url = self._settings.supabase_url.rstrip("/") + (
                    "/rest/v1/rpc/fetch_generation_job_encrypted_payload"
                )
                headers = service_role_headers(
                    self._settings.supabase_service_role_key, prefer=None
                )
                with httpx.Client(timeout=self._timeout_seconds) as client:
                    response = client.post(url, json=payload, headers=headers)
                    response.raise_for_status()
                    result = response.json()
        except GenerationPayloadLoadError:
            raise
        except Exception as exc:
            # Never propagate transport details or response bodies.
            raise GenerationPayloadLoadError("encrypted payload RPC fetch failed") from exc

        if not isinstance(result, list) or len(result) != 1 or not isinstance(result[0], dict):
            raise GenerationPayloadLoadError("encrypted payload RPC returned an invalid record")
        row = result[0]
        required = (
            "job_id", "owner_id", "provider", "model", "modality",
            "encryption_version", "nonce_base64", "ciphertext_base64",
        )
        if any(not isinstance(row.get(key), str) or not row[key] for key in required[:5] + required[6:]):
            raise GenerationPayloadLoadError("encrypted payload RPC record is incomplete")
        version = row.get("encryption_version")
        if isinstance(version, bool) or not isinstance(version, int):
            raise GenerationPayloadLoadError("encrypted payload version is invalid")
        if row["job_id"] != job_id:
            raise GenerationPayloadLoadError("encrypted payload RPC identity mismatch")
        return EncryptedGenerationPayloadRecord(
            job_id=row["job_id"],
            owner_id=row["owner_id"],
            provider=row["provider"],
            model=row["model"],
            modality=row["modality"],
            encryption_version=version,
            nonce_b64=row["nonce_base64"],
            ciphertext_b64=row["ciphertext_base64"],
        )
