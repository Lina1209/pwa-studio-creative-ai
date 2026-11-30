import logging
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings

logger = logging.getLogger(__name__)

# Only these legacy columns are known to exist in the live production schema.
_MEDIA_SELECT = "id,project_id,file_name,file_type,created_at,metadata"
VISIBLE_ASSET_OR_FILTER = "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)"

_PRIVATE_METADATA_KEYS = {
    "deletion_status", "deletion_requested_at", "deletion_error_code",
    "storage_path", "object_path", "bucket_id", "bucket", "signed_url",
    "download_url", "upload_url", "service_role_key", "access_token",
}


def _headers(settings: Settings) -> dict[str, str]:
    key = settings.supabase_service_role_key or ""
    headers = {
        "apikey": key,
        "Accept": "application/json",
    }
    # Legacy service_role keys are JWTs. New sb_secret_* keys are sent via apikey only.
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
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
             limit: int = 30, offset: int = 0) -> list[dict]:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media library is not configured.")
    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    params = {
        "select": _MEDIA_SELECT,
        "owner_id": f"eq.{owner_id}",
        "order": "created_at.desc,id.desc",
        # Legacy rows without a lifecycle marker stay visible; anything marked
        # pending/completed/dead_letter is hidden from normal reads.
        "or": VISIBLE_ASSET_OR_FILTER,
    }
    if asset_id is not None:
        params["id"] = f"eq.{asset_id}"
        params["limit"] = "1"
    else:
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


def list_media(settings: Settings, owner_id: str, *, limit: int = 30, offset: int = 0) -> dict:
    try:
        verified_owner = UUID(owner_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="A valid user identity is required.") from exc
    rows = _request(settings, owner_id=verified_owner, limit=limit, offset=offset)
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
