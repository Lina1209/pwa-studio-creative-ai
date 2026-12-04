"""Owner-scoped character library backed by the canonical public.characters/media_assets schema.

The legacy studio_characters table remains untouched for backwards compatibility.
Source media objects are never copied, overwritten, or deleted by this service.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.image_service import _headers, _rest

IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _signed_image_url(settings: Settings, storage_path: str) -> str | None:
    """Create a short-lived URL only after the asset has passed owner checks."""
    url = (
        f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/"
        f"studio-media/{storage_path}"
    )
    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.post(url, json={"expiresIn": 1800}, headers=_headers(settings))
            response.raise_for_status()
            signed = response.json()
        signed_path = signed.get("signedURL") or signed.get("signedUrl")
        if not isinstance(signed_path, str) or not signed_path:
            return None
        if signed_path.startswith("http"):
            return signed_path
        return settings.supabase_url.rstrip("/") + "/storage/v1" + signed_path
    except (httpx.HTTPError, ValueError):
        return None


def list_characters(settings: Settings, owner_id: str, include_archived: bool = False) -> list[dict]:
    params = {
        "owner_id": f"eq.{owner_id}",
        "select": "id,name,description,appearance_notes,is_archived,created_at,updated_at",
        "order": "updated_at.desc",
        "limit": "100",
    }
    if not include_archived:
        params["is_archived"] = "eq.false"
    rows = _rest(settings, "GET", "characters", params=params) or []
    if not rows:
        return []

    character_ids = {str(row["id"]) for row in rows}
    refs = _rest(settings, "GET", "character_media_references", params={
        "owner_id": f"eq.{owner_id}",
        "select": "id,character_id,asset_id,created_at",
        "order": "created_at.asc",
        "limit": "500",
    }) or []
    refs = [ref for ref in refs if str(ref.get("character_id")) in character_ids]
    asset_ids = sorted({str(ref.get("asset_id")) for ref in refs if ref.get("asset_id")})
    assets: dict[str, dict[str, Any]] = {}
    if asset_ids:
        # IDs originate from UUID columns, not user-provided filter text.
        asset_rows = _rest(settings, "GET", "media_assets", params={
            "owner_id": f"eq.{owner_id}",
            "id": "in.(" + ",".join(asset_ids) + ")",
            "select": "id,file_name,file_type,storage_path,metadata,created_at",
            "limit": "500",
        }) or []
        for asset in asset_rows:
            path = asset.get("storage_path")
            mime = asset.get("file_type")
            if (
                isinstance(path, str)
                and path.startswith(f"{owner_id}/images/")
                and isinstance(mime, str)
                and mime.lower() in IMAGE_MIME_TYPES
            ):
                assets[str(asset["id"])] = asset

    grouped: dict[str, list[dict]] = {}
    for ref in refs:
        asset = assets.get(str(ref.get("asset_id")))
        if not asset:
            continue
        image_url = _signed_image_url(settings, asset["storage_path"])
        if not image_url:
            continue
        grouped.setdefault(str(ref["character_id"]), []).append({
            "id": ref.get("id"),
            "asset_id": ref.get("asset_id"),
            "image_url": image_url,
            "mime_type": asset.get("file_type"),
            "created_at": ref.get("created_at"),
        })
    return [{**row, "references": grouped.get(str(row["id"]), [])} for row in rows]


def create_character(settings: Settings, owner_id: str, name: str, description: str = "",
                     appearance_notes: str = "") -> dict:
    clean_name = " ".join(name.split()).strip() if isinstance(name, str) else ""
    if not 1 <= len(clean_name) <= 80:
        raise HTTPException(status_code=422, detail="Имя персонажа должно содержать от 1 до 80 символов.")
    if not isinstance(description, str) or len(description) > 2000:
        raise HTTPException(status_code=422, detail="Описание не должно превышать 2000 символов.")
    if not isinstance(appearance_notes, str) or len(appearance_notes) > 2000:
        raise HTTPException(status_code=422, detail="Примечания о внешности не должны превышать 2000 символов.")
    rows = _rest(settings, "POST", "characters", json_body={
        "owner_id": owner_id,
        "name": clean_name,
        "description": description.strip(),
        "appearance_notes": appearance_notes.strip(),
        "is_archived": False,
        "updated_at": _now(),
    }, headers={"Prefer": "return=representation"})
    if not rows:
        raise HTTPException(status_code=502, detail="Не удалось сохранить персонажа.")
    return {**rows[0], "references": []}


def update_character(settings: Settings, owner_id: str, character_id: str, changes: dict) -> dict:
    allowed = {"name", "description", "appearance_notes"}
    payload = {key: value for key, value in changes.items() if key in allowed}
    if not payload:
        raise HTTPException(status_code=422, detail="Нет полей для обновления.")
    if "name" in payload:
        payload["name"] = " ".join(payload["name"].split()).strip() if isinstance(payload["name"], str) else ""
        if not 1 <= len(payload["name"]) <= 80:
            raise HTTPException(status_code=422, detail="Имя персонажа должно содержать от 1 до 80 символов.")
    for key in ("description", "appearance_notes"):
        if key in payload and (not isinstance(payload[key], str) or len(payload[key]) > 2000):
            raise HTTPException(status_code=422, detail="Текстовые поля не должны превышать 2000 символов.")
        if key in payload:
            payload[key] = payload[key].strip()
    payload["updated_at"] = _now()
    rows = _rest(settings, "PATCH", "characters", params={
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}",
    }, json_body=payload, headers={"Prefer": "return=representation"})
    if not rows:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашем аккаунте.")
    return rows[0]


def archive_character(settings: Settings, owner_id: str, character_id: str) -> dict:
    rows = _rest(settings, "PATCH", "characters", params={
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}",
    }, json_body={"is_archived": True, "updated_at": _now()},
       headers={"Prefer": "return=representation"})
    if not rows:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашем аккаунте.")
    return {"id": character_id, "is_archived": True}


def add_character_reference(settings: Settings, owner_id: str, character_id: str, asset_id: str) -> dict:
    character = _rest(settings, "GET", "characters", params={
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}",
        "is_archived": "eq.false", "select": "id", "limit": "1",
    }) or []
    if not character:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашем аккаунте.")
    asset = _rest(settings, "GET", "media_assets", params={
        "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}",
        "select": "id,file_type,storage_path", "limit": "1",
    }) or []
    if not asset:
        raise HTTPException(status_code=404, detail="Изображение не найдено в вашей личной галерее.")
    path = asset[0].get("storage_path")
    mime = asset[0].get("file_type")
    if (
        not isinstance(path, str)
        or not path.startswith(f"{owner_id}/images/")
        or not isinstance(mime, str)
        or mime.lower() not in IMAGE_MIME_TYPES
    ):
        raise HTTPException(status_code=404, detail="Изображение не найдено в вашей личной галерее.")
    _rest(settings, "POST", "character_media_references", json_body={
        "owner_id": owner_id, "character_id": character_id, "asset_id": asset_id,
    }, headers={"Prefer": "resolution=merge-duplicates,return=representation"})
    return {"character_id": character_id, "asset_id": asset_id, "attached": True}


def remove_character_reference(settings: Settings, owner_id: str, character_id: str, asset_id: str) -> dict:
    character = _rest(settings, "GET", "characters", params={
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}", "select": "id", "limit": "1",
    }) or []
    if not character:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашем аккаунте.")
    _rest(settings, "DELETE", "character_media_references", params={
        "owner_id": f"eq.{owner_id}", "character_id": f"eq.{character_id}", "asset_id": f"eq.{asset_id}",
    })
    return {"character_id": character_id, "asset_id": asset_id, "attached": False}
