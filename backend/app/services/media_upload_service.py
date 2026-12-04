import logging
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_library_service import _ensure_owned_project, _valid_uuid

logger = logging.getLogger(__name__)

MEDIA_BUCKET = "studio-media"
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
SIGNED_UPLOAD_TTL_SECONDS = 2 * 60 * 60

# Keep this allowlist aligned with the private studio-media bucket configuration.
ALLOWED_MEDIA_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "audio/mpeg": ".mp3",
    "audio/mp4": ".m4a",
    "audio/wav": ".wav",
    "audio/ogg": ".ogg",
    "audio/webm": ".weba",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
}


def _safe_display_name(value: str) -> str:
    # Display name only; object keys are always generated server-side.
    name = PurePosixPath(value.replace("\\", "/")).name.strip()
    name = "".join(ch for ch in name if ch.isprintable() and ch not in {"/", "\\\\"})
    name = name[:180].strip(" .")
    if not name or name in {".", ".."}:
        raise HTTPException(status_code=422, detail="A valid file name is required.")
    return name


def prepare_media_upload(
    settings: Settings,
    owner_id: str,
    *,
    file_name: str,
    mime_type: str,
    file_size_bytes: int,
    project_id: str | None = None,
) -> dict:
    uid = _valid_uuid(owner_id, "account ID")
    if not isinstance(file_size_bytes, int) or isinstance(file_size_bytes, bool) or not 1 <= file_size_bytes <= MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File size must be between 1 byte and 100 MiB.")
    normalized_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    extension = ALLOWED_MEDIA_TYPES.get(normalized_mime)
    if extension is None:
        raise HTTPException(status_code=415, detail="This media format is not supported.")
    safe_name = _safe_display_name(file_name)

    if project_id is not None:
        project = _valid_uuid(project_id, "project ID")
        _ensure_owned_project(settings, uid, project)

    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")

    # Never accept a client-supplied bucket or object key. A fresh key prevents overwrite.
    object_id = str(uuid4())
    object_path = f"{uid}/{object_id}{extension}"
    encoded_path = quote(object_path, safe="/")
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/upload/sign/{MEDIA_BUCKET}/{encoded_path}"
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    if settings.supabase_service_role_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {settings.supabase_service_role_key}"

    try:
        response = httpx.post(url, headers=headers, json={}, timeout=12.0)
        response.raise_for_status()
        payload = response.json()
        signed_path = payload.get("url")
        token = payload.get("token")
        if not isinstance(signed_path, str) or not isinstance(token, str) or not token:
            raise ValueError("Storage did not return a signed upload token.")
        if signed_path.startswith("https://") or signed_path.startswith("http://"):
            upload_url = signed_path
        else:
            upload_url = f"{settings.supabase_url.rstrip('/')}/storage/v1{signed_path if signed_path.startswith('/') else '/' + signed_path}"
        separator = "&" if "?" in upload_url else "?"
        upload_url = f"{upload_url}{separator}token={quote(token, safe='')}"
    except httpx.HTTPStatusError as exc:
        logger.warning("Storage signed-upload preparation failed: status_code=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="Media storage could not prepare the upload.") from exc
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.warning("Storage signed-upload preparation failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media storage is temporarily unavailable.") from exc

    return {
        "asset_id": object_id,
        "file_name": safe_name,
        "mime_type": normalized_mime,
        "max_bytes": MAX_UPLOAD_BYTES,
        "upload_url": upload_url,
        "expires_in": SIGNED_UPLOAD_TTL_SECONDS,
        "project_id": project_id,
    }
