from datetime import datetime, timezone
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings


ASSET_PUBLIC_FIELDS = "id,project_id,file_name,file_type,metadata,created_at,archived_at"
SAFE_METADATA_FIELDS = {
    "mime_type", "file_size_bytes", "width_px", "height_px",
    "duration_ms", "sha256", "verification",
}


def _safe_media_metadata(value: dict | None) -> dict:
    metadata = value if isinstance(value, dict) else {}
    return {key: metadata[key] for key in SAFE_METADATA_FIELDS if key in metadata}


def _valid_uuid(value: str, label: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail=f"A valid {label} is required.") from exc


def _request(settings: Settings, table: str, method: str, *, params=None, json_body=None, prefer=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Accept": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    try:
        response = httpx.request(
            method,
            f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}",
            headers=headers,
            params=params,
            json=json_body,
            timeout=12.0,
        )
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Media storage rejected the request.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Media storage is temporarily unavailable.") from exc


def _public_asset(row: dict) -> dict:
    # Never expose Storage object paths or internal owner IDs in the library listing.
    return {
        "id": row["id"],
        "project_id": row.get("project_id"),
        "file_name": row["file_name"],
        "file_type": row["file_type"],
        "metadata": _safe_media_metadata(row.get("metadata")),
        "created_at": row["created_at"],
        "archived_at": row.get("archived_at"),
    }


def _ensure_owned_project(settings: Settings, owner_id: str, project_id: str) -> None:
    rows = _request(settings, "projects", "GET", params={
        "select": "id",
        "id": f"eq.{project_id}",
        "owner_id": f"eq.{owner_id}",
        "limit": "1",
    })
    if not rows:
        # Do not disclose whether another account owns this project.
        raise HTTPException(status_code=404, detail="Project not found.")


def list_media_assets(
    settings: Settings,
    owner_id: str,
    *,
    project_id: str | None = None,
    limit: int = 30,
    offset: int = 0,
    archived_only: bool = False,
) -> list[dict]:
    uid = _valid_uuid(owner_id, "account ID")
    if project_id is not None:
        project = _valid_uuid(project_id, "project ID")
        _ensure_owned_project(settings, uid, project)
    rows = _request(settings, "media_assets", "GET", params={
        "select": ASSET_PUBLIC_FIELDS,
        "owner_id": f"eq.{uid}",
        **({"project_id": f"eq.{project}"} if project_id is not None else {}),
        "archived_at": "not.is.null" if archived_only else "is.null",
        "order": "created_at.desc,id.desc",
        "limit": str(limit),
        "offset": str(offset),
    })
    return [_public_asset(row) for row in rows]


def get_media_asset(settings: Settings, owner_id: str, asset_id: str) -> dict:
    uid = _valid_uuid(owner_id, "account ID")
    asset = _valid_uuid(asset_id, "media asset ID")
    rows = _request(settings, "media_assets", "GET", params={
        "select": ASSET_PUBLIC_FIELDS,
        "id": f"eq.{asset}",
        "owner_id": f"eq.{uid}",
        "limit": "1",
    })
    if not rows:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return _public_asset(rows[0])





def set_media_asset_archived(settings: Settings, owner_id: str, asset_id: str, *, archived: bool) -> dict:
    """Change only archived_at; never replace metadata or mutate file/storage fields."""
    uid = _valid_uuid(owner_id, "account ID")
    asset = _valid_uuid(asset_id, "media asset ID")
    desired_value = datetime.now(timezone.utc).isoformat() if archived else None
    current_filter = "is.null" if archived else "not.is.null"
    updated = _request(settings, "media_assets", "PATCH", params={
        "id": f"eq.{asset}", "owner_id": f"eq.{uid}",
        "archived_at": current_filter, "select": "id,archived_at",
    }, json_body={"archived_at": desired_value}, prefer="return=representation")
    if updated:
        return {"id": updated[0]["id"], "archived": updated[0].get("archived_at") is not None,
                "archived_at": updated[0].get("archived_at")}
    rows = _request(settings, "media_assets", "GET", params={
        "select": "id,archived_at", "id": f"eq.{asset}", "owner_id": f"eq.{uid}", "limit": "1",
    })
    if not rows:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    current_value = rows[0].get("archived_at")
    if bool(current_value) != archived:
        raise HTTPException(status_code=409, detail="Media asset archive state changed; refresh and retry.")
    return {"id": rows[0]["id"], "archived": bool(current_value), "archived_at": current_value}

def list_exact_duplicate_assets(
    settings: Settings,
    owner_id: str,
    asset_id: str,
    *,
    limit: int = 20,
) -> list[dict]:
    uid = _valid_uuid(owner_id, "account ID")
    asset = _valid_uuid(asset_id, "media asset ID")
    source_rows = _request(settings, "media_assets", "GET", params={
        "select": "id,metadata,archived_at",
        "id": f"eq.{asset}",
        "owner_id": f"eq.{uid}",
        "limit": "1",
    })
    if not source_rows:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    source_metadata = source_rows[0].get("metadata")
    if not isinstance(source_metadata, dict):
        return []
    digest = source_metadata.get("sha256")
    source_is_archived = source_rows[0].get("archived_at") is not None
    if not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest):
        return []

    rows = _request(settings, "media_assets", "GET", params={
        "select": ASSET_PUBLIC_FIELDS,
        "owner_id": f"eq.{uid}",
        "id": f"neq.{asset}",
        "metadata->>sha256": f"eq.{digest}",
        "archived_at": "not.is.null" if source_is_archived else "is.null",
        "order": "created_at.desc,id.desc",
        "limit": str(max(1, min(limit, 50))),
    })
    return [_public_asset(row) for row in rows]
