from datetime import datetime, timezone
from pathlib import PurePosixPath
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_service import VISIBLE_ASSET_OR_FILTER
from app.services.supabase_rest import service_role_headers

IMAGE_REFERENCE_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


def _is_owned_image_path(value: object, owner_id: str) -> bool:
    if not isinstance(value, str) or not value or "\\" in value:
        return False
    raw_parts = value.split("/")
    if any(part in {"", ".", ".."} for part in raw_parts):
        return False
    path = PurePosixPath(value)
    return (
        not path.is_absolute()
        and len(path.parts) >= 3
        and path.parts[0] == owner_id
        and all(part not in {"", ".", ".."} for part in path.parts)
    )


def _uuid(value: str, label: str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"A valid {label} ID is required.") from exc


def _request(settings: Settings, method: str, table: str, *, params=None, payload=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Character storage is not configured.")
    headers = service_role_headers(settings.supabase_service_role_key, prefer="return=representation")
    try:
        response = httpx.request(
            method,
            f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}",
            headers=headers,
            params=params,
            json=payload,
            timeout=12.0,
        )
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        if status == 409 or (status == 400 and "23505" in exc.response.text):
            raise HTTPException(status_code=409, detail="This character reference already exists.") from exc
        # PostgREST returns an empty array for a missing row. A real 404 usually
        # means the endpoint/table/schema is unavailable and must not look like an empty library.
        raise HTTPException(status_code=502, detail="Character storage rejected the request.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Character storage is temporarily unavailable.") from exc


def _owned_character(settings: Settings, owner_id: str, character_id: str) -> dict:
    rows = _request(settings, "GET", "characters", params={
        "select": "id,owner_id,name,description,appearance_notes,is_archived,created_at,updated_at",
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}", "limit": "1",
    })
    if not rows:
        raise HTTPException(status_code=404, detail="Character not found.")
    return rows[0]


def list_characters(settings: Settings, owner_id: str, *, limit: int = 50, offset: int = 0) -> list[dict]:
    uid = _uuid(owner_id, "account")
    rows = _request(settings, "GET", "characters", params={
        "select": "id,name,description,appearance_notes,is_archived,created_at,updated_at",
        "owner_id": f"eq.{uid}", "order": "updated_at.desc", "limit": str(limit), "offset": str(offset),
    })
    return rows


def create_character(settings: Settings, owner_id: str, *, name: str, description: str = "",
                     appearance_notes: str = "") -> dict:
    uid = _uuid(owner_id, "account")
    clean_name = name.strip()
    clean_description = description.strip()
    clean_appearance = appearance_notes.strip()
    if not 1 <= len(clean_name) <= 80:
        raise HTTPException(status_code=422, detail="Character name must contain 1–80 characters.")
    if len(clean_description) > 2000 or len(clean_appearance) > 2000:
        raise HTTPException(status_code=422, detail="Character descriptions must be no longer than 2000 characters.")
    rows = _request(settings, "POST", "characters", payload={
        "owner_id": uid, "name": clean_name, "description": clean_description,
        "appearance_notes": clean_appearance, "updated_at": datetime.now(timezone.utc).isoformat(),
    })
    if not rows:
        raise HTTPException(status_code=502, detail="Could not save the character.")
    return rows[0]


def update_character(settings: Settings, owner_id: str, character_id: str, changes: dict) -> dict:
    uid = _uuid(owner_id, "account")
    cid = _uuid(character_id, "character")
    _owned_character(settings, uid, cid)
    allowed = {"name", "description", "appearance_notes", "is_archived"}
    if not changes or set(changes) - allowed:
        raise HTTPException(status_code=400, detail="No valid character changes were supplied.")
    payload = {}
    for key in ("name", "description", "appearance_notes"):
        if key in changes:
            value = str(changes[key]).strip()
            maximum = 80 if key == "name" else 2000
            if (key == "name" and not 1 <= len(value) <= maximum) or len(value) > maximum:
                raise HTTPException(status_code=422, detail=f"Invalid {key.replace('_', ' ')} length.")
            payload[key] = value
    if "is_archived" in changes:
        if not isinstance(changes["is_archived"], bool):
            raise HTTPException(status_code=422, detail="is_archived must be true or false.")
        payload["is_archived"] = changes["is_archived"]
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    rows = _request(settings, "PATCH", "characters", params={
        "id": f"eq.{cid}", "owner_id": f"eq.{uid}",
        "select": "id,name,description,appearance_notes,is_archived,created_at,updated_at",
    }, payload=payload)
    if not rows:
        raise HTTPException(status_code=404, detail="Character not found.")
    return rows[0]


def delete_character(settings: Settings, owner_id: str, character_id: str) -> dict:
    uid = _uuid(owner_id, "account")
    cid = _uuid(character_id, "character")
    rows = _request(settings, "DELETE", "characters", params={
        "id": f"eq.{cid}", "owner_id": f"eq.{uid}", "select": "id",
    })
    if not rows:
        raise HTTPException(status_code=404, detail="Character not found.")
    return {"deleted": True, "id": cid}


def list_character_references(settings: Settings, owner_id: str, character_id: str, *, limit: int = 50, offset: int = 0) -> list[dict]:
    uid = _uuid(owner_id, "account")
    cid = _uuid(character_id, "character")
    _owned_character(settings, uid, cid)
    refs = _request(settings, "GET", "character_media_references", params={
        "select": "asset_id,created_at", "owner_id": f"eq.{uid}",
        "character_id": f"eq.{cid}", "order": "created_at.asc", "limit": str(limit), "offset": str(offset),
    })
    if not refs:
        return []
    asset_ids = [str(row["asset_id"]) for row in refs if row.get("asset_id")]
    assets = _request(settings, "GET", "media_assets", params={
        "select": "id,file_name,file_type,storage_path,created_at", "owner_id": f"eq.{uid}",
        "id": f"in.({','.join(asset_ids)})", "limit": "50",
        "or": VISIBLE_ASSET_OR_FILTER,
    })
    by_id = {
        str(row["id"]): row for row in assets
        if _is_owned_image_path(row.get("storage_path"), uid)
        and str(row.get("file_type", "")).lower() in IMAGE_REFERENCE_TYPES
    }
    return [{
        "asset_id": str(ref["asset_id"]),
        "created_at": ref.get("created_at"),
        "file_name": by_id[str(ref["asset_id"])].get("file_name"),
        "file_type": by_id[str(ref["asset_id"])].get("file_type"),
    } for ref in refs if str(ref.get("asset_id")) in by_id]


def add_character_reference(settings: Settings, owner_id: str, character_id: str, asset_id: str) -> dict:
    uid = _uuid(owner_id, "account")
    cid = _uuid(character_id, "character")
    aid = _uuid(asset_id, "media asset")
    _owned_character(settings, uid, cid)
    assets = _request(settings, "GET", "media_assets", params={
        "select": "id,file_type,storage_path", "id": f"eq.{aid}", "owner_id": f"eq.{uid}",
        "limit": "1", "or": VISIBLE_ASSET_OR_FILTER,
    })
    if not assets or not _is_owned_image_path(assets[0].get("storage_path"), uid):
        raise HTTPException(status_code=404, detail="Private image asset not found.")
    if str(assets[0].get("file_type", "")).lower() not in IMAGE_REFERENCE_TYPES:
        raise HTTPException(status_code=415, detail="Character references must be PNG, JPEG, WebP or GIF images.")
    existing = _request(settings, "GET", "character_media_references", params={
        "select": "id", "owner_id": f"eq.{uid}", "character_id": f"eq.{cid}",
        "asset_id": f"eq.{aid}", "limit": "1",
    })
    if existing:
        return {"character_id": cid, "asset_id": aid, "already_linked": True}
    try:
        rows = _request(settings, "POST", "character_media_references", payload={
            "owner_id": uid, "character_id": cid, "asset_id": aid,
        })
    except HTTPException as exc:
        # The unique constraint is the final guard against concurrent duplicate requests.
        # Re-read after a conflict so the API remains idempotent under a race.
        if exc.status_code != 409:
            raise
        existing = _request(settings, "GET", "character_media_references", params={
            "select": "id", "owner_id": f"eq.{uid}", "character_id": f"eq.{cid}",
            "asset_id": f"eq.{aid}", "limit": "1",
        })
        if existing:
            return {"character_id": cid, "asset_id": aid, "already_linked": True}
        raise
    if not rows:
        raise HTTPException(status_code=502, detail="Could not attach the private image to this character.")
    return {"character_id": cid, "asset_id": aid, "already_linked": False}


def remove_character_reference(settings: Settings, owner_id: str, character_id: str, asset_id: str) -> dict:
    uid = _uuid(owner_id, "account")
    cid = _uuid(character_id, "character")
    aid = _uuid(asset_id, "media asset")
    _owned_character(settings, uid, cid)
    rows = _request(settings, "DELETE", "character_media_references", params={
        "owner_id": f"eq.{uid}", "character_id": f"eq.{cid}",
        "asset_id": f"eq.{aid}", "select": "asset_id",
    })
    if not rows:
        raise HTTPException(status_code=404, detail="Character image reference not found.")
    return {"removed": True, "character_id": cid, "asset_id": aid}
