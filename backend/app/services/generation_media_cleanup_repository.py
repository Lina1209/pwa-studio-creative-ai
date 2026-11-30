"""Service-role PostgREST adapter for proposal 0017 cleanup RPCs.

This adapter is not wired to application startup or any route. It is safe to
instantiate only inside a separately configured worker process after the
proposal's SQL has been reviewed and applied to a dedicated environment.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx

from app.core.config import Settings
from app.services.generation_media_cleanup_worker import ClaimedGenerationCleanup


class SupabaseGenerationCleanupRepository:
    """Minimal RPC adapter; credentials remain server-side and are never logged."""

    def __init__(self, settings: Settings):
        self._settings = settings

    def _rpc(self, function_name: str, payload: dict[str, Any]) -> Any:
        base_url = self._settings.supabase_url
        service_key = self._settings.supabase_service_role_key
        if not base_url or not service_key:
            raise RuntimeError("generation_cleanup_repository_not_configured")
        url = f"{base_url.rstrip('/')}/rest/v1/rpc/{function_name}"
        headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(
                timeout=httpx.Timeout(10.0, connect=3.0),
                follow_redirects=False,
            ) as client:
                response = client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            # Never propagate response bodies, credentials, or arbitrary URLs.
            raise RuntimeError("generation_cleanup_repository_unavailable") from exc

    def claim_batch(
        self, *, worker_id: str, batch_size: int, lease_seconds: int
    ) -> list[ClaimedGenerationCleanup]:
        if not isinstance(worker_id, str) or not 1 <= len(worker_id.strip()) <= 100:
            raise ValueError("worker_id_invalid")
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or not 1 <= batch_size <= 20:
            raise ValueError("cleanup_batch_size_invalid")
        if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) or not 30 <= lease_seconds <= 1800:
            raise ValueError("cleanup_lease_seconds_invalid")

        rows = self._rpc(
            "claim_generation_media_cleanup_jobs",
            {
                "p_worker_id": worker_id.strip(),
                "p_batch_size": batch_size,
                "p_lease_seconds": lease_seconds,
            },
        )
        if not isinstance(rows, list) or len(rows) > batch_size:
            raise RuntimeError("generation_cleanup_claim_response_invalid")

        claims: list[ClaimedGenerationCleanup] = []
        seen: set[UUID] = set()
        try:
            for row in rows:
                if not isinstance(row, dict):
                    raise ValueError
                raw_attempt = row["attempt_count"]
                if not isinstance(raw_attempt, int) or isinstance(raw_attempt, bool):
                    raise ValueError
                claim = ClaimedGenerationCleanup(
                    cleanup_job_id=UUID(row["cleanup_job_id"]),
                    owner_id=UUID(row["owner_id"]),
                    object_path=row["object_path"],
                    reason_code=row["reason_code"],
                    attempt_count=raw_attempt,
                    lease_token=UUID(row["lease_token"]),
                )
                if (
                    claim.cleanup_job_id in seen
                    or not isinstance(claim.object_path, str)
                    or not isinstance(claim.reason_code, str)
                    or not 1 <= claim.attempt_count <= 8
                ):
                    raise ValueError
                seen.add(claim.cleanup_job_id)
                claims.append(claim)
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError("generation_cleanup_claim_response_invalid") from exc
        return claims

    def is_referenced(self, claim: ClaimedGenerationCleanup) -> bool:
        """Read only the owner-bound media reference before deleting an orphan."""
        base_url = self._settings.supabase_url
        service_key = self._settings.supabase_service_role_key
        if not base_url or not service_key:
            raise RuntimeError("generation_cleanup_repository_not_configured")
        url = f"{base_url.rstrip('/')}/rest/v1/media_assets"
        headers = {
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(
                timeout=httpx.Timeout(10.0, connect=3.0),
                follow_redirects=False,
            ) as client:
                response = client.get(
                    url,
                    params={
                        "select": "id,owner_id",
                        "owner_id": "eq." + str(claim.owner_id),
                        "storage_path": "eq." + claim.object_path,
                        "limit": "2",
                    },
                    headers=headers,
                )
                response.raise_for_status()
                rows = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RuntimeError("generation_cleanup_reference_check_unavailable") from exc

        if not isinstance(rows, list) or len(rows) > 1:
            raise RuntimeError("generation_cleanup_reference_response_invalid")
        if not rows:
            return False
        row = rows[0]
        try:
            if not isinstance(row, dict) or UUID(row["owner_id"]) != claim.owner_id:
                raise ValueError
            UUID(row["id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError("generation_cleanup_reference_response_invalid") from exc
        return True

    def complete(self, claim: ClaimedGenerationCleanup) -> bool:
        result = self._rpc(
            "complete_generation_media_cleanup",
            {
                "p_cleanup_job_id": str(claim.cleanup_job_id),
                "p_lease_token": str(claim.lease_token),
            },
        )
        if not isinstance(result, bool):
            raise RuntimeError("generation_cleanup_completion_response_invalid")
        return result

    def fail(
        self,
        claim: ClaimedGenerationCleanup,
        *,
        error_code: str,
        retryable: bool,
        retry_after_seconds: int,
    ) -> str:
        if not isinstance(error_code, str) or not 1 <= len(error_code) <= 100:
            raise ValueError("cleanup_error_code_invalid")
        if not isinstance(retryable, bool):
            raise ValueError("cleanup_retryable_invalid")
        if (
            not isinstance(retry_after_seconds, int)
            or isinstance(retry_after_seconds, bool)
            or not 1 <= retry_after_seconds <= 21600
        ):
            raise ValueError("cleanup_retry_delay_invalid")
        result = self._rpc(
            "fail_generation_media_cleanup",
            {
                "p_cleanup_job_id": str(claim.cleanup_job_id),
                "p_lease_token": str(claim.lease_token),
                "p_error_code": error_code,
                "p_retryable": retryable,
                "p_retry_after_seconds": retry_after_seconds,
            },
        )
        if result not in ("retry", "dead_letter", "stale_lease"):
            raise RuntimeError("generation_cleanup_failure_response_invalid")
        return result
