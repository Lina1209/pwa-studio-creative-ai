"""Bounded, owner-scoped generation job history reads."""
from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.generation_job_status_service import (
    _ALLOWED_STATUSES,
    _ALLOWED_TYPES,
    _SELECT,
    _canonical_uuid,
)

def list_generation_jobs(settings: Settings, owner_id: str, limit: int = 20, offset: int = 0) -> list[dict]:
    """List a small page of the caller's jobs; never return private job payloads."""
    verified_owner = _canonical_uuid(owner_id)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 50:
        raise HTTPException(status_code=422, detail="Invalid page size.")
    if not isinstance(offset, int) or isinstance(offset, bool) or not 0 <= offset <= 10000:
        raise HTTPException(status_code=422, detail="Invalid page offset.")

    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Generation history is temporarily unavailable.")

    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/generation_jobs"
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Accept": "application/json",
    }
    params = {
        "select": _SELECT,
        "user_id": f"eq.{verified_owner}",
        "order": "created_at.desc,id.desc",
        "limit": str(limit),
        "offset": str(offset),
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
        raise HTTPException(
            status_code=503,
            detail="Generation history is temporarily unavailable.",
        ) from exc

    if not isinstance(rows, list) or len(rows) > limit:
        raise HTTPException(status_code=503, detail="Generation history is temporarily unavailable.")

    result = []
    for row in rows:
        if not isinstance(row, dict):
            raise HTTPException(status_code=503, detail="Generation history is temporarily unavailable.")
        job_id = row.get("id")
        try:
            canonical_job_id = _canonical_uuid(job_id)
        except HTTPException as exc:
            raise HTTPException(status_code=503, detail="Generation history is temporarily unavailable.") from exc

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
            raise HTTPException(status_code=503, detail="Generation history is temporarily unavailable.")

        result.append({
            "id": canonical_job_id,
            "status": status,
            "job_type": job_type,
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
            "completed_at": row.get("completed_at"),
            "attempt_count": attempt_count,
            "max_attempts": max_attempts,
        })
    return result
