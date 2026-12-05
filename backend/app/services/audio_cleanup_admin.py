"""Owner-admin controls for exhausted audio cleanup markers."""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException

from app.core.config import Settings
from app.services.music_service import _rest


def list_exhausted_audio_cleanup(settings: Settings) -> list[dict]:
    rows = _rest(
        settings,
        "GET",
        "generation_jobs",
        params={
            "select": "id,owner_id,kind,settings,created_at,updated_at",
            "kind": "in.(music,speech)",
            "settings->storage_cleanup->>required": "eq.true",
            "settings->storage_cleanup->>exhausted": "eq.true",
            "limit": "100",
            "order": "updated_at.asc",
        },
    )
    if not isinstance(rows, list):
        raise HTTPException(status_code=502, detail="Cleanup queue returned an invalid response.")

    result = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        settings_data = row.get("settings")
        marker = settings_data.get("storage_cleanup") if isinstance(settings_data, dict) else None
        if not isinstance(marker, dict) or marker.get("required") is not True or marker.get("exhausted") is not True:
            continue
        # Never expose prompts, object paths, provider payloads, or credentials.
        result.append({
            "job_id": row.get("id"),
            "owner_id": row.get("owner_id"),
            "kind": row.get("kind"),
            "attempt_count": marker.get("attempt_count"),
            "last_attempt_at": marker.get("last_attempt_at"),
            "first_failed_at": marker.get("first_failed_at"),
            "last_error": marker.get("last_error") if isinstance(marker.get("last_error"), list) else [],
            "metadata_cleanup_pending": marker.get("metadata_cleanup_pending") is True,
            "object_cleanup_pending": marker.get("object_cleanup_pending") is True,
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
        })
    return result


def requeue_exhausted_audio_cleanup(
    settings: Settings, job_id: UUID, actor_user_id: str
) -> dict:
    try:
        actor_id = UUID(actor_user_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=403, detail="Administrator identity is invalid.") from exc

    result = _rest(
        settings,
        "POST",
        "rpc/admin_requeue_audio_cleanup",
        json_body={"p_job_id": str(job_id), "p_actor_user_id": str(actor_id)},
    )
    if isinstance(result, list):
        result = result[0] if result else None
    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail="Cleanup retry returned an invalid response.")

    status = result.get("status")
    if status == "not_found":
        raise HTTPException(status_code=404, detail="Exhausted cleanup task was not found.")
    if status == "lease_active":
        raise HTTPException(status_code=409, detail="Cleanup task is currently leased by a worker.")
    if status != "queued":
        raise HTTPException(status_code=409, detail="Cleanup task cannot be requeued in its current state.")
    return result
