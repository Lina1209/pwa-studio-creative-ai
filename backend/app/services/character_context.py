"""Resolve an owner's reusable character profile and optional private reference image."""
from __future__ import annotations

import base64
import hashlib
import json
from uuid import UUID
from urllib.parse import quote

import httpx
from fastapi import HTTPException

from app.core.config import Settings

MAX_CHARACTER_REFERENCE_BYTES = 5 * 1024 * 1024
ALLOWED_REFERENCE_MIME = {"image/png", "image/jpeg", "image/webp"}


def _matches_image_signature(data: bytes, mime: str) -> bool:
    if mime == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if mime == "image/webp":
        return len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False



def _headers(settings: Settings) -> dict[str, str]:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Личное хранилище не настроено на сервере.")
    key = settings.supabase_service_role_key
    return {"apikey": key, "Authorization": f"Bearer {key}", "Accept": "application/json"}


def _get_rows(settings: Settings, table: str, params: dict) -> list[dict]:
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}"
    try:
        with httpx.Client(timeout=20.0) as client:
            response = client.get(url, params=params, headers=_headers(settings))
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Не удалось прочитать профиль персонажа.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Библиотека персонажей временно недоступна.") from exc
    return payload if isinstance(payload, list) else []


def resolve_character_context(settings: Settings, owner_id: str, character_id: str | None, *, include_reference_image: bool = True) -> dict:
    """Return bounded prompt context and a validated private reference image for this owner."""
    if not character_id:
        return {"prompt_suffix": "", "reference_image_base64": None, "reference_image_mime": None,
                "reference_image_sha256": None, "character_id": None, "voice_profile": {}}
    try:
        character_id = str(UUID(character_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="Некорректный идентификатор персонажа.") from exc
    rows = _get_rows(settings, "character_library", {
        "select": "id,owner_id,name,description,appearance_lock,voice_profile,reference_asset_id,archived_at",
        "id": f"eq.{character_id}", "owner_id": f"eq.{owner_id}", "limit": "1",
    })
    if not rows:
        # Do not reveal whether another owner's character exists.
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашей библиотеке.")
    character = rows[0]
    if character.get("id") != character_id or character.get("owner_id") != owner_id:
        raise HTTPException(status_code=404, detail="Персонаж не найден в вашей библиотеке.")
    if character.get("archived_at"):
        raise HTTPException(status_code=409, detail="Этот персонаж находится в архиве.")
    appearance = character.get("appearance_lock")
    if not isinstance(appearance, dict):
        appearance = {}
    # Only descriptive fields are forwarded; arbitrary profile keys are not treated as instructions.
    description = str(character.get("description") or "")[:1000]
    visual = {key: appearance.get(key) for key in ("description", "hair", "eyes", "face", "skin", "build", "distinctive_features", "style")
              if isinstance(appearance.get(key), (str, int, float, bool))}
    visual_text = json.dumps(visual, ensure_ascii=False, separators=(",", ":"))[:1200]
    name = str(character.get("name") or "Персонаж")[:120]
    prompt_suffix = (
        f"\n\nREFERENCE CHARACTER CONSISTENCY — depict the same established character named {name}. "
        "Preserve the following visual identity; do not redesign or change recognizable features. "
        f"Description: {description}. Appearance lock: {visual_text}. "
        "Clothing, pose, lighting, camera angle and emotion may change only when requested."
    )[:2600]

    reference_base64 = None
    reference_mime = None
    reference_digest = None
    asset_id = character.get("reference_asset_id")
    if include_reference_image and asset_id:
        assets = _get_rows(settings, "media_assets", {
            "select": "id,owner_id,bucket_id,object_path,mime_type,file_size_bytes",
            "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}", "limit": "1",
        })
        if not assets:
            raise HTTPException(status_code=409, detail="Эталонное изображение персонажа недоступно.")
        asset = assets[0]
        if asset.get("id") != asset_id or asset.get("owner_id") != owner_id:
            raise HTTPException(status_code=409, detail="Эталонное изображение персонажа недоступно.")
        object_path = asset.get("object_path")
        mime = asset.get("mime_type")
        size = asset.get("file_size_bytes")
        if (asset.get("bucket_id") != "studio-media" or mime not in ALLOWED_REFERENCE_MIME
                or not isinstance(object_path, str) or not object_path.startswith(f"{owner_id}/")
                or ".." in object_path.split("/") or not isinstance(size, int)
                or size <= 0 or size > MAX_CHARACTER_REFERENCE_BYTES):
            raise HTTPException(status_code=422, detail="Эталонный файл персонажа не прошёл проверку безопасности.")
        encoded_path = quote(object_path, safe="/")
        url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{encoded_path}"
        try:
            with httpx.Client(timeout=httpx.Timeout(25.0, connect=8.0)) as client:
                response = client.get(url, headers=_headers(settings))
                response.raise_for_status()
                data = response.content
        except httpx.HTTPStatusError as exc:
            raise HTTPException(status_code=502, detail="Не удалось загрузить эталонное изображение персонажа.") from exc
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=503, detail="Хранилище эталонных изображений временно недоступно.") from exc
        if (not data or len(data) > MAX_CHARACTER_REFERENCE_BYTES or len(data) != size
                or not _matches_image_signature(data, mime)):
            raise HTTPException(status_code=422, detail="Эталонный файл не прошёл проверку размера и формата.")
        reference_base64 = base64.b64encode(data).decode("ascii")
        reference_mime = mime
        reference_digest = hashlib.sha256(data).hexdigest()

    return {"prompt_suffix": prompt_suffix, "reference_image_base64": reference_base64,
            "reference_image_mime": reference_mime, "reference_image_sha256": reference_digest,
            "character_id": character_id,
            "voice_profile": character.get("voice_profile") if isinstance(character.get("voice_profile"), dict) else {}}
