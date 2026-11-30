"""Owner-scoped, minimal generation-job status reads.

This service is called only after the API has verified the Supabase bearer
JWT. The owner UUID is passed from the verified JWT subject, never request
input. Service-role credentials remain server-side.
"""
from __future__ import annotations

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings

_ALLOWED_STATUSES = {"queued", "running", "retry_wait", "succeeded", "failed", "cancelled"}
_ALLOWED_TYPES = {
    "image_generation", "video_generation", "audio_generation",
    "speech_generation", "ai_processing", "media_export",
}
_SELECT = "id,status,job_type,created_at,updated_at,completed_at,attempt_count,max_attempts"


def _canonical_uuid(value: str) -> str:
    try:
        parsed = UUID(value)
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=404, detail="Generation job not found.") from exc
    canonical = str(parsed)
    if value != canonical:
        raise HTTPException(status_code=404, detail="Generation job not found.")
    return canonical


def get_generation_job_status(settings: Settings, owner_id: str, job_id: str) -> dict:
    """Return a deliberately small receipt, indistinguishable for foreign IDs."""
    verified_owner = _canonical_uuid(owner_id)
    requested_job = _canonical_uuid(job_id)

    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Generation status is temporarily unavailable.")

    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/generation_jobs"
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Accept": "application/json",
    }
    params = {
        "select": _SELECT,
        "id": f"eq.{requested_job}",
        "user_id": f"eq.{verified_owner}",
        "limit": "2",
    }

    try:
        with httpx.Client(
            timeout=httpx.Timeout(8.0, connect=3.0),
            follow_redirects=False,
        ) as client:
            response = client.get(url, params=params, headers=headers)
            response.raise_for_status()
            rows = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        # Do not leak upstream response bodies, URLs, or service credentials.
        raise HTTPException(
            status_code=503,
            detail="Generation status is temporarily unavailable.",
        ) from exc

    if not isinstance(rows, list) or len(rows) > 1:
        raise HTTPException(status_code=503, detail="Generation status is temporarily unavailable.")
    if not rows:
        # Same response for a missing job and another user's job.
        raise HTTPException(status_code=404, detail="Generation job not found.")

    row = rows[0]
    if not isinstance(row, dict):
        raise HTTPException(status_code=503, detail="Generation status is temporarily unavailable.")

    status = row.get("status")
    job_type = row.get("job_type")
    attempt_count = row.get("attempt_count")
    max_attempts = row.get("max_attempts")
    if (
        not isinstance(status, str)
        or status not in _ALLOWED_STATUSES
        or not isinstance(job_type, str)
        or job_type not in _ALLOWED_TYPES
        or not isinstance(attempt_count, int)
        or isinstance(attempt_count, bool)
        or not 0 <= attempt_count <= 8
        or not isinstance(max_attempts, int)
        or isinstance(max_attempts, bool)
        or not 1 <= max_attempts <= 8
        or attempt_count > max_attempts
    ):
        raise HTTPException(status_code=503, detail="Generation status is temporarily unavailable.")

    # Explicit field allowlist: never return request_snapshot, prompt, provider
    # references, idempotency key, outbox payload, or internal error codes.
    return {
        "id": requested_job,
        "status": status,
        "job_type": job_type,
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
        "completed_at": row.get("completed_at"),
        "attempt_count": attempt_count,
        "max_attempts": max_attempts,
    }
