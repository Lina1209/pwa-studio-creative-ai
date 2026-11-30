"""Private, owner-scoped character library. Source media assets are never modified or deleted."""
from __future__ import annotations

from datetime import datetime, timezone
from fastapi import HTTPException

from app.core.config import Settings
from app.services.image_service import _rest, list_saved_images


def list_characters(settings: Settings, owner_id: str, include_archived: bool = False) -> list[dict]:
    params = {
        "owner_id": f"eq.{owner_id}",
        "select": "id,name,description,appearance_notes,is_archived,created_at,updated_at",
        "order": "updated_at.desc",
        "limit": "100",
    }
    if not include_archived:
        params["is_archived"] = "eq.false"
    rows = _rest(settings, "GET", "studio_characters", params=params) or []
    refs = _rest(settings, "GET", "studio_character_references", params={
        "owner_id": f"eq.{owner_id}", "select": "id,character_id,asset_id,created_at",
        "order": "created_at.asc", "limit": "500",
    }) or []
    images = {str(item["id"]): item for item in list_saved_images(settings, owner_id, limit=60)}
    grouped: dict[str, list[dict]] = {}
    for ref in refs:
        asset = images.get(str(ref.get("asset_id")))
        if asset:
            grouped.setdefault(str(ref.get("character_id")), []).append({
                "id": ref.get("id"), "asset_id": ref.get("asset_id"),
                "image_url": asset.get("image_url"), "mime_type": asset.get("mime_type"),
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
    rows = _rest(settings, "POST", "studio_characters", json_body={
        "owner_id": owner_id, "name": clean_name, "description": description.strip(),
        "appearance_notes": appearance_notes.strip(),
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
    payload["updated_at"] = datetime.now(timezone.utc).isoformat()
    rows = _rest(settings, "PATCH", "studio_characters", params={
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}",
    }, json_body=payload, headers={"Prefer": "return=representation"})
    if not rows:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашем аккаунте.")
    return rows[0]


def archive_character(settings: Settings, owner_id: str, character_id: str) -> dict:
    rows = _rest(settings, "PATCH", "studio_characters", params={
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}",
    }, json_body={"is_archived": True, "updated_at": datetime.now(timezone.utc).isoformat()},
       headers={"Prefer": "return=representation"})
    if not rows:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашем аккаунте.")
    return {"id": character_id, "is_archived": True}


def add_character_reference(settings: Settings, owner_id: str, character_id: str, asset_id: str) -> dict:
    character = _rest(settings, "GET", "studio_characters", params={
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}",
        "is_archived": "eq.false", "select": "id", "limit": "1",
    }) or []
    if not character:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашем аккаунте.")
    asset = _rest(settings, "GET", "media_assets", params={
        "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}", "kind": "eq.image",
        "bucket_id": "eq.studio-media", "select": "id,object_path", "limit": "1",
    }) or []
    if not asset or not isinstance(asset[0].get("object_path"), str) or not asset[0]["object_path"].startswith(f"{owner_id}/images/"):
        raise HTTPException(status_code=404, detail="Изображение не найдено в вашей личной галерее.")
    _rest(settings, "POST", "studio_character_references", json_body={
        "owner_id": owner_id, "character_id": character_id, "asset_id": asset_id,
    }, headers={"Prefer": "resolution=merge-duplicates,return=representation"})
    return {"character_id": character_id, "asset_id": asset_id, "attached": True}


def remove_character_reference(settings: Settings, owner_id: str, character_id: str, asset_id: str) -> dict:
    character = _rest(settings, "GET", "studio_characters", params={
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}", "select": "id", "limit": "1",
    }) or []
    if not character:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашем аккаунте.")
    _rest(settings, "DELETE", "studio_character_references", params={
        "owner_id": f"eq.{owner_id}", "character_id": f"eq.{character_id}", "asset_id": f"eq.{asset_id}",
    })
    return {"character_id": character_id, "asset_id": asset_id, "attached": False}
