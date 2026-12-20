import logging
from datetime import datetime, timezone
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_service import _public_asset, VISIBLE_ASSET_OR_FILTER
from app.services.supabase_rest import service_role_headers

logger = logging.getLogger(__name__)

def _load_raw_asset(settings: Settings, owner: UUID, asset: UUID, *, include_deleted: bool = False) -> dict:
    """Read the owner-scoped raw row so public metadata filtering cannot erase private DB state."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media library is not configured.")
    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            response = client.get(
                endpoint,
                params={
                    "select": "id,file_name,metadata",
                    "id": f"eq.{asset}",
                    "owner_id": f"eq.{owner}",
                    "limit": "1",
                    **({} if include_deleted else {"or": VISIBLE_ASSET_OR_FILTER}),
                },
                headers=service_role_headers(settings.supabase_service_role_key or "", prefer=None),
            )
            response.raise_for_status()
            rows = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Media metadata lookup failed: upstream_status=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="Media metadata could not be loaded.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media metadata lookup failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Media metadata could not be loaded.") from exc

    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return rows[0]



def set_media_deletion_status(settings: Settings, owner_id: str, asset_id: str, *, restore: bool = False) -> dict:
    """Move an owner's asset to trash or restore it; never delete the Storage object."""
    try:
        owner = UUID(owner_id)
        asset = UUID(asset_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Media asset not found.") from exc

    current = _load_raw_asset(settings, owner, asset, include_deleted=True)
    metadata = dict(current.get("metadata") if isinstance(current.get("metadata"), dict) else {})
    status = metadata.get("deletion_status") or "active"
    if restore:
        if status != "trashed":
            raise HTTPException(status_code=409, detail="Media asset is not in the trash.")
        metadata["deletion_status"] = "active"
        metadata.pop("deletion_requested_at", None)
        metadata.pop("deletion_error_code", None)
    else:
        if status != "active":
            raise HTTPException(status_code=409, detail="Media asset is not active.")
        metadata["deletion_status"] = "trashed"
        metadata["deletion_requested_at"] = datetime.now(timezone.utc).isoformat()

    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            # Conditional PATCH is the compare-and-set: Postgres updates the row
            # only if it still has the state observed above. Competing transitions
            # therefore cannot both succeed.
            expected_state_filter = (
                "(metadata->>deletion_status.eq.trashed)"
                if restore
                else "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)"
            )
            response = client.patch(
                endpoint,
                params={
                    "id": "eq." + str(asset),
                    "owner_id": "eq." + str(owner),
                    "or": expected_state_filter,
                },
                json={"metadata": metadata},
                headers=service_role_headers(settings.supabase_service_role_key or "", prefer="return=representation"),
            )
            response.raise_for_status()
            rows = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Media trash update failed: upstream_status=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="Media asset status could not be saved.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media trash update failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Media asset status could not be saved.") from exc
    if not isinstance(rows, list) or not rows:
        # The owner-scoped lookup found the asset, but another request changed its state.
        raise HTTPException(status_code=409, detail="Media asset status changed. Refresh and try again.")
    return _public_asset(rows[0])


_ALLOWED_CATEGORIES = {
    "image", "video", "audio", "voice", "music", "background", "sfx", "nature",
    "project", "ad", "social", "education", "coach", "mini_film", "music_video",
    "documentary", "scene", "export", "thumbnail", "reference", "other",
}


def update_media_metadata(settings: Settings, owner_id: str, asset_id: str, payload: dict) -> dict:
    """Update user-facing metadata for one private asset, scoped to its owner."""
    try:
        owner = UUID(owner_id)
        asset = UUID(asset_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Media asset not found.") from exc

    current = _load_raw_asset(settings, owner, asset)
    current_metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
    metadata = dict(current_metadata)

    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="Invalid media metadata.")

    if "file_name" in payload:
        name = payload["file_name"]
        if (not isinstance(name, str) or not name.strip() or len(name.strip()) > 120
                or "/" in name or chr(92) in name or any(ord(char) < 32 for char in name)):
            raise HTTPException(status_code=422, detail="File name must contain 1–120 safe characters.")
        file_name = name.strip()
    else:
        file_name = current.get("file_name") or "media"

    if "category" in payload:
        category = payload["category"]
        if not isinstance(category, str) or category not in _ALLOWED_CATEGORIES:
            raise HTTPException(status_code=422, detail="Unsupported media category.")
        metadata["category"] = category

    if "description" in payload:
        description = payload["description"]
        if not isinstance(description, str) or len(description) > 500:
            raise HTTPException(status_code=422, detail="Description must be at most 500 characters.")
        metadata["description"] = description.strip()

    if "tags" in payload:
        tags = payload["tags"]
        if not isinstance(tags, list) or len(tags) > 20 or any(
            not isinstance(tag, str) or not tag.strip() or len(tag.strip()) > 40 for tag in tags
        ):
            raise HTTPException(status_code=422, detail="Provide up to 20 valid tags, each no longer than 40 characters.")
        metadata["tags"] = list(dict.fromkeys(tag.strip() for tag in tags))

    for key in ("is_favorite", "is_archived"):
        if key in payload:
            if not isinstance(payload[key], bool):
                raise HTTPException(status_code=422, detail=f"{key} must be true or false.")
            metadata[key] = payload[key]

    if "collection" in payload:
        collection = payload["collection"]
        if not isinstance(collection, str) or len(collection) > 60:
            raise HTTPException(status_code=422, detail="Collection name must be at most 60 characters.")
        metadata["collection"] = collection.strip()

    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            response = client.patch(
                endpoint,
                params={
                    "id": f"eq.{asset}",
                    "owner_id": f"eq.{owner}",
                    # Metadata edits must not race a trash transition or revive a trashed row.
                    "or": "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)",
                },
                json={"file_name": file_name, "metadata": metadata},
                headers=service_role_headers(settings.supabase_service_role_key or "", prefer="return=representation"),
            )
            response.raise_for_status()
            rows = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Media metadata update failed: upstream_status=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="Media metadata could not be saved.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media metadata update failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Media metadata could not be saved.") from exc

    if not isinstance(rows, list) or not rows:
        # The asset existed during the owner-scoped read, but may have entered
        # the trash before this conditional update reached Postgres.
        raise HTTPException(status_code=409, detail="Media asset status changed. Restore it before editing.")
    return _public_asset(rows[0])
