"""Read-only reconciliation of a user's private media bucket and asset rows."""
import hashlib
import logging

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_library_service import _valid_uuid

logger = logging.getLogger(__name__)
MEDIA_BUCKET = "studio-media"
PAGE_SIZE = 500
MAX_PAGES = 10


def reconcile_owned_media(settings: Settings, owner_id: str) -> dict:
    """Compare one owner's Storage objects with DB rows; never mutate either side."""
    uid = _valid_uuid(owner_id, "account ID")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")

    base = settings.supabase_url.rstrip("/")
    key = settings.supabase_service_role_key
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"}
    object_paths: set[str] = set()
    asset_rows: dict[str, dict] = {}
    complete = True

    # Storage list API returns names relative to the requested owner prefix.
    for page in range(MAX_PAGES):
        try:
            response = httpx.post(
                f"{base}/storage/v1/object/list/{MEDIA_BUCKET}",
                headers={**headers, "Content-Type": "application/json"},
                json={
                    "prefix": f"{uid}/",
                    "limit": PAGE_SIZE,
                    "offset": page * PAGE_SIZE,
                    "sortBy": {"column": "name", "order": "asc"},
                },
                timeout=20.0,
            )
            response.raise_for_status()
            objects = response.json()
            if not isinstance(objects, list):
                raise ValueError("Unexpected Storage list response.")
        except httpx.HTTPStatusError as exc:
            logger.warning("Media reconciliation Storage list failed: status_code=%s", exc.response.status_code)
            raise HTTPException(status_code=503, detail="Media storage could not be checked right now.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Media reconciliation Storage list failed: error_type=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="Media storage could not be checked right now.") from exc

        for item in objects:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            # Folder placeholders have no object id and are not files.
            if isinstance(name, str) and name and item.get("id") is not None:
                # Storage API versions differ on whether the name includes the requested prefix.
                object_path = name if name.startswith(f"{uid}/") else f"{uid}/{name.lstrip('/')}"
                if not any(part in {"", ".", ".."} for part in object_path.split("/")):
                    object_paths.add(object_path)
        if len(objects) < PAGE_SIZE:
            break
    else:
        complete = False

    # PostgREST pagination; only this authenticated owner's rows are queried.
    for page in range(MAX_PAGES):
        try:
            response = httpx.get(
                f"{base}/rest/v1/media_assets",
                headers=headers,
                params={
                    "select": "id,file_name,storage_path",
                    "owner_id": f"eq.{uid}",
                    "order": "id.asc",
                    "limit": str(PAGE_SIZE),
                    "offset": str(page * PAGE_SIZE),
                },
                timeout=20.0,
            )
            response.raise_for_status()
            rows = response.json()
            if not isinstance(rows, list):
                raise ValueError("Unexpected media asset list response.")
        except httpx.HTTPStatusError as exc:
            logger.warning("Media reconciliation asset query failed: status_code=%s", exc.response.status_code)
            raise HTTPException(status_code=503, detail="The media library could not be checked right now.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Media reconciliation asset query failed: error_type=%s", type(exc).__name__)
            raise HTTPException(status_code=503, detail="The media library could not be checked right now.") from exc

        for row in rows:
            path = row.get("storage_path") if isinstance(row, dict) else None
            if isinstance(path, str) and path.startswith(f"{uid}/"):
                asset_rows[path] = row
        if len(rows) < PAGE_SIZE:
            break
    else:
        complete = False

    registered_paths = set(asset_rows)
    orphan_paths = sorted(object_paths - registered_paths) if complete else []
    missing_paths = sorted(registered_paths - object_paths) if complete else []

    # Return opaque IDs and original display names only; never expose Storage keys.
    def safe_object_id(path: str) -> str:
        # A basename can collide (for example, cover.png and cover.jpg).
        # A short digest is stable for a given object but reveals no path data.
        return hashlib.sha256(path.encode("utf-8")).hexdigest()[:20]

    return {
        "scan_complete": complete,
        "storage_objects_scanned": len(object_paths),
        "database_assets_scanned": len(asset_rows),
        "orphaned_storage_objects": [{"object_id": safe_object_id(path)} for path in orphan_paths],
        "assets_missing_storage_objects": [
            {"asset_id": asset_rows[path].get("id"), "file_name": asset_rows[path].get("file_name")}
            for path in missing_paths
        ],
        "automatic_changes": 0,
    }
