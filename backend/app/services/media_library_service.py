"""Owner-scoped media library listing and short-lived private playback URLs."""
from __future__ import annotations

from pathlib import PurePosixPath

from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers
from app.services.media_asset_adapter import IMAGE_MIME_TYPES
from app.services.media_service import VISIBLE_ASSET_OR_FILTER

ALLOWED_MEDIA_TYPES = IMAGE_MIME_TYPES | {"image/gif"} | {
    "video/mp4", "video/webm", "video/quicktime",
    "audio/mpeg", "audio/mp4", "audio/wav", "audio/x-wav",
    "audio/ogg", "audio/webm",
}
SIGNED_URL_TTL_SECONDS = 1800


def _is_owner_storage_path(value: object, owner_id: str) -> bool:
    if not isinstance(value, str) or not value or "\\" in value:
        return False
    path = PurePosixPath(value)
    return (
        not path.is_absolute()
        and len(path.parts) >= 3
        and path.parts[0] == owner_id
        and all(part not in {"", ".", ".."} for part in path.parts)
    )


def _headers(settings: Settings) -> dict[str, str]:
    if not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Хранилище медиатеки не настроено.")
    try:
        return service_role_headers(settings.supabase_service_role_key, prefer=None)
    except ValueError as exc:
        raise HTTPException(status_code=503, detail="Хранилище медиатеки не настроено.") from exc


def _rest(settings: Settings, method: str, table: str, *, params=None):
    if not settings.supabase_url:
        raise HTTPException(status_code=503, detail="Хранилище медиатеки не настроено.")
    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.request(method, f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}",
                                      params=params, headers=_headers(settings))
            response.raise_for_status()
            return response.json() if response.content else None
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Не удалось получить данные медиатеки.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail="Хранилище медиатеки временно недоступно.") from exc


def _signed_url(settings: Settings, owner_id: str, asset: dict) -> str:
    path, mime = asset.get("storage_path"), asset.get("file_type")
    if (not _is_owner_storage_path(path, owner_id)
            or mime not in ALLOWED_MEDIA_TYPES):
        raise HTTPException(status_code=404, detail="Медиаматериал не найден.")
    encoded_path = quote(path, safe="/")
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/studio-media/{encoded_path}"
    try:
        with httpx.Client(timeout=15.0) as client:
            response = client.post(url, json={"expiresIn": SIGNED_URL_TTL_SECONDS}, headers=_headers(settings))
            response.raise_for_status()
            body = response.json()
        signed = body.get("signedURL") or body.get("signedUrl")
        if not isinstance(signed, str) or not signed:
            raise ValueError("Storage did not return a signed URL")
        return signed if signed.startswith("http") else settings.supabase_url.rstrip("/") + "/storage/v1" + signed
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Не удалось открыть защищённую ссылку на файл.") from exc


def list_media_assets(settings: Settings, owner_id: str, media_type: str = "all", limit: int = 60) -> list[dict]:
    """List caller-owned generated media; never expose permanent storage URLs."""
    if media_type not in {"all", "image", "video", "audio"}:
        raise HTTPException(status_code=422, detail="Тип должен быть all, image, video или audio.")
    params = {"owner_id": f"eq.{owner_id}",
              "select": "id,file_name,file_type,storage_path,metadata,created_at",
              "order": "created_at.desc", "limit": str(max(1, min(int(limit), 100))),
              "or": VISIBLE_ASSET_OR_FILTER}
    if media_type == "image":
        params["file_type"] = "in.(image/png,image/jpeg,image/webp,image/gif)"
    elif media_type in {"video", "audio"}:
        params["file_type"] = f"like.{media_type}/*"
    rows = _rest(settings, "GET", "media_assets", params=params) or []
    result = []
    for row in rows:
        if row.get("file_type") not in ALLOWED_MEDIA_TYPES:
            continue
        path = row.get("storage_path")
        if not _is_owner_storage_path(path, owner_id):
            continue
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        mime = row.get("file_type", "")
        result.append({"id": row.get("id"), "file_name": row.get("file_name"),
                       "file_type": mime, "media_type": mime.split("/", 1)[0],
                       "created_at": row.get("created_at"),
                       "file_size_bytes": metadata.get("file_size_bytes", metadata.get("size_bytes")),
                       "duration_seconds": metadata.get("duration_seconds"),
                       "prompt": metadata.get("prompt") or metadata.get("text") or "",
                       "provider": metadata.get("provider") or metadata.get("source")})
    return result


def get_media_asset_url(settings: Settings, owner_id: str, asset_id: str) -> dict:
    try:
        asset_uuid = str(UUID(str(asset_id)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=404, detail="Медиаматериал не найден.") from exc
    rows = _rest(settings, "GET", "media_assets", params={
        "id": f"eq.{asset_uuid}", "owner_id": f"eq.{owner_id}",
        "select": "id,file_name,file_type,storage_path,metadata,created_at", "limit": "1",
        "or": VISIBLE_ASSET_OR_FILTER})
    if not rows:
        raise HTTPException(status_code=404, detail="Медиаматериал не найден.")
    asset = rows[0]
    return {"id": asset["id"], "file_name": asset.get("file_name"),
            "file_type": asset.get("file_type"),
            "playback_url": _signed_url(settings, owner_id, asset),
            "expires_in_seconds": SIGNED_URL_TTL_SECONDS}
