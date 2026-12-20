import logging
import re
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers

logger = logging.getLogger(__name__)

# Only these legacy columns are known to exist in the live production schema.
_MEDIA_SELECT = "id,project_id,file_name,file_type,created_at,metadata"
VISIBLE_ASSET_OR_FILTER = "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)"
_VIDEO_CONTENT_FILTERS = {"ad", "social", "education", "coach", "mini_film", "music_video", "documentary", "scene", "export"}
_ALLOWED_MEDIA_FILTERS = {"all", "image", "video", "audio", "favorite", "archived", "trash"} | {f"video:{item}" for item in _VIDEO_CONTENT_FILTERS}
_ALLOWED_MEDIA_SORTS = {"newest": "created_at.desc,id.desc", "oldest": "created_at.asc,id.asc", "name": "file_name.asc,id.asc"}

_PRIVATE_METADATA_KEYS = {
    "deletion_status", "deletion_requested_at", "deletion_error_code",
    "storage_path", "object_path", "bucket_id", "bucket", "signed_url",
    "download_url", "upload_url", "service_role_key", "access_token",
}


def _headers(settings: Settings) -> dict[str, str]:
    headers = service_role_headers(settings.supabase_service_role_key or "", prefer=None)
    headers["Accept"] = "application/json"
    return headers


def _safe_metadata(value):
    if isinstance(value, dict):
        return {
            str(key): _safe_metadata(item)
            for key, item in value.items()
            if not any(token in str(key).lower() for token in ("path", "url", "token", "bucket", "secret", "service_role", "access_key")) and str(key).lower() not in _PRIVATE_METADATA_KEYS
        }
    if isinstance(value, list):
        return [_safe_metadata(item) for item in value]
    return value


def _public_asset(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "project_id": row.get("project_id"),
        "file_name": row.get("file_name"),
        "file_type": row.get("file_type"),
        "created_at": row.get("created_at"),
        "metadata": _safe_metadata(row.get("metadata") or {}),
    }


def _request(settings: Settings, *, asset_id: UUID | None = None, owner_id: UUID,
             limit: int = 30, offset: int = 0, query: str | None = None,
             media_filter: str = "all", sort: str = "newest") -> list[dict]:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media library is not configured.")
    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    params = {
        "select": _MEDIA_SELECT,
        "owner_id": f"eq.{owner_id}",
        "order": _ALLOWED_MEDIA_SORTS.get(sort, _ALLOWED_MEDIA_SORTS["newest"]),
    }
    if asset_id is not None:
        # Legacy rows without a lifecycle marker stay visible; anything marked
        # pending/completed/dead_letter is hidden from normal reads.
        params["or"] = VISIBLE_ASSET_OR_FILTER
        params["id"] = f"eq.{asset_id}"
        params["limit"] = "1"
    else:
        if media_filter == "trash":
            conditions = ["metadata->>deletion_status.eq.trashed"]
        else:
            conditions = [f"or{VISIBLE_ASSET_OR_FILTER}"]
            if media_filter == "archived":
                conditions.append("metadata->>is_archived.eq.true")
            else:
                conditions.append("or(metadata->>is_archived.is.null,metadata->>is_archived.eq.false)")
        if media_filter == "favorite":
            conditions.append("metadata->>is_favorite.eq.true")
        elif media_filter in {"image", "video", "audio"}:
            conditions.append(f"file_type.like.{media_filter}/*")
        elif media_filter.startswith("video:"):
            conditions.append("file_type.like.video/*")
            conditions.append(f"metadata->>category.eq.{media_filter.split(':', 1)[1]}")
        if query:
            pattern = f"*{query}*"
            conditions.append(
                "or(file_name.ilike." + pattern
                + ",metadata->>description.ilike." + pattern
                + ",metadata->>tags.ilike." + pattern
                + ",metadata->>collection.ilike." + pattern + ")"
            )
        params["and"] = "(" + ",".join(conditions) + ")"
        params["limit"] = str(limit)
        params["offset"] = str(offset)
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            response = client.get(endpoint, params=params, headers=_headers(settings))
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, list):
                raise ValueError("Unexpected media API response")
            return data
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning("Media metadata read failed: status_code=%s", status)
        raise HTTPException(status_code=502, detail="Media library is temporarily unavailable.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media metadata read failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Media library is temporarily unavailable.") from exc


def list_media(settings: Settings, owner_id: str, *, limit: int = 30, offset: int = 0,
               query: str | None = None, media_filter: str = "all", sort: str = "newest") -> dict:
    try:
        verified_owner = UUID(owner_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="A valid user identity is required.") from exc
    if media_filter not in _ALLOWED_MEDIA_FILTERS:
        raise HTTPException(status_code=422, detail="Unsupported media filter.")
    if sort not in _ALLOWED_MEDIA_SORTS:
        raise HTTPException(status_code=422, detail="Unsupported media sort.")
    if query is not None:
        if not isinstance(query, str) or len(query) > 100:
            raise HTTPException(status_code=422, detail="Search query must be at most 100 characters.")
        query = re.sub(r"[^0-9A-Za-zА-Яа-яЁё _-]", " ", query)
        query = " ".join(query.split())[:100] or None
    rows = _request(settings, owner_id=verified_owner, limit=limit, offset=offset,
                    query=query, media_filter=media_filter, sort=sort)
    return {
        "items": [_public_asset(row) for row in rows],
        "limit": limit,
        "offset": offset,
    }


def get_media(settings: Settings, owner_id: str, asset_id: str) -> dict:
    try:
        verified_owner = UUID(owner_id)
        verified_asset = UUID(asset_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Media asset not found.") from exc
    rows = _request(settings, owner_id=verified_owner, asset_id=verified_asset)
    if not rows:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return _public_asset(rows[0])
