import hashlib
import logging
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_library_service import _ensure_owned_project, _safe_media_metadata, _valid_uuid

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
        if not isinstance(signed_path, str) or not signed_path.startswith("/object/upload/sign/"):
            raise ValueError("Storage did not return a valid signed upload URL.")
        # Storage versions differ: some include the token in url, others return it separately.
        token = payload.get("token")
        if isinstance(token, str) and token and "token=" not in signed_path:
            separator = "&" if "?" in signed_path else "?"
            signed_path = f"{signed_path}{separator}token={quote(token, safe='')}"
        if "token=" not in signed_path:
            raise ValueError("Storage did not return a signed upload token.")
        upload_url = f"{settings.supabase_url.rstrip('/')}/storage/v1{signed_path}"
    except httpx.HTTPStatusError as exc:
        logger.warning("Storage signed-upload preparation failed: status_code=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="Media storage could not prepare the upload.") from exc
    except (httpx.HTTPError, ValueError, KeyError, AttributeError) as exc:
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


from urllib.parse import quote as quote_path


def _sniff_media_type(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return "audio/mpeg"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"fLaC"):
        return "audio/flac"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "audio/wav"
    if data.startswith(b"\x1aE\xdf\xa3"):
        return "video/webm"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        if brand in {b"M4A ", b"M4B ", b"M4P "}:
            return "audio/mp4"
        if brand in {b"qt  "}:
            return "video/quicktime"
        return "video/mp4"
    return None


def complete_media_upload(
    settings: Settings,
    owner_id: str,
    *,
    asset_id: str,
    file_name: str,
    mime_type: str,
    file_size_bytes: int,
    project_id: str | None = None,
) -> dict:
    uid = _valid_uuid(owner_id, "account ID")
    object_id = _valid_uuid(asset_id, "media asset ID")
    normalized_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    extension = ALLOWED_MEDIA_TYPES.get(normalized_mime)
    if extension is None:
        raise HTTPException(status_code=415, detail="This media format is not supported.")
    if not isinstance(file_size_bytes, int) or isinstance(file_size_bytes, bool) or not 1 <= file_size_bytes <= MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File size must be between 1 byte and 100 MiB.")
    safe_name = _safe_display_name(file_name)
    project = None
    if project_id is not None:
        project = _valid_uuid(project_id, "project ID")
        _ensure_owned_project(settings, uid, project)
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")

    object_path = f"{uid}/{object_id}{extension}"
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{MEDIA_BUCKET}/{quote_path(object_path, safe='/')}"
    headers = {"apikey": settings.supabase_service_role_key, "Accept": "application/octet-stream"}
    if settings.supabase_service_role_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {settings.supabase_service_role_key}"
    try:
        response = httpx.get(url, headers=headers, timeout=30.0)
        response.raise_for_status()
        body = response.content
    except httpx.HTTPStatusError as exc:
        logger.warning("Media upload verification failed: status_code=%s", exc.response.status_code)
        raise HTTPException(status_code=422, detail="Uploaded media was not found or could not be verified.") from exc
    except httpx.HTTPError as exc:
        logger.warning("Media upload verification failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media storage is temporarily unavailable.") from exc

    if len(body) != file_size_bytes:
        raise HTTPException(status_code=422, detail="Uploaded file size does not match the prepared upload.")
    detected_mime = _sniff_media_type(body)
    if detected_mime != normalized_mime:
        raise HTTPException(status_code=415, detail="The file content does not match the selected media format.")
    digest = hashlib.sha256(body).hexdigest()
    metadata = {
        "mime_type": detected_mime,
        "bucket_id": MEDIA_BUCKET,
        "file_size_bytes": len(body),
        "sha256": digest,
        "verification": "server_content_signature_and_sha256",
    }
    # Make ordinary client retries idempotent. A DB unique constraint is still
    # required to close the narrow concurrent-request race (proposed separately).
    lookup_headers = dict(headers)
    # The preceding Storage download requests octet-stream bytes; PostgREST
    # requires JSON content negotiation for table lookups and representations.
    lookup_headers["Accept"] = "application/json"
    lookup_url = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    try:
        existing_response = httpx.get(
            lookup_url,
            headers=lookup_headers,
            params={
                "select": "id,owner_id,project_id,file_name,file_type,metadata,created_at,storage_path",
                "owner_id": f"eq.{uid}",
                "storage_path": f"eq.{object_path}",
                "limit": "1",
            },
            timeout=12.0,
        )
        existing_response.raise_for_status()
        existing_rows = existing_response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Media asset retry lookup failed: status_code=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="The media library could not verify this upload.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media asset retry lookup failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The media library is temporarily unavailable.") from exc
    if existing_rows:
        existing = existing_rows[0]
        if existing.get("file_type") != detected_mime or existing.get("metadata", {}).get("sha256") != digest:
            raise HTTPException(status_code=409, detail="This upload identifier is already registered with different content.")
        if existing.get("project_id") != project:
            raise HTTPException(status_code=409, detail="This upload is already linked to a different project.")
        return {
            "id": existing["id"],
            "project_id": existing.get("project_id"),
            "file_name": existing["file_name"],
            "file_type": existing.get("file_type"),
            "metadata": _safe_media_metadata(existing.get("metadata")),
            "created_at": existing.get("created_at"),
        }

    insert_payload = {
        "owner_id": uid,
        "project_id": project,
        "file_name": safe_name,
        "file_type": detected_mime,
        "storage_path": object_path,
        "metadata": metadata,
    }
    insert_headers = dict(headers)
    insert_headers.update({
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    })
    try:
        inserted = httpx.post(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets",
            headers=insert_headers,
            json=insert_payload,
            timeout=15.0,
        )
        inserted.raise_for_status()
        rows = inserted.json()
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            raise ValueError("Asset record was not returned.")
    except httpx.HTTPStatusError as exc:
        # A DB unique constraint may reject a concurrent retry. Re-read the
        # owner-scoped object row and return it only when the verified bytes match.
        if exc.response.status_code == 409:
            try:
                conflict_response = httpx.get(
                    lookup_url,
                    headers=lookup_headers,
                    params={
                        "select": "id,owner_id,project_id,file_name,file_type,metadata,created_at,storage_path",
                        "owner_id": f"eq.{uid}",
                        "storage_path": f"eq.{object_path}",
                        "limit": "1",
                    },
                    timeout=12.0,
                )
                conflict_response.raise_for_status()
                conflict_rows = conflict_response.json()
                if conflict_rows:
                    existing = conflict_rows[0]
                    existing_metadata = existing.get("metadata") or {}
                    if (
                        existing.get("file_type") == detected_mime
                        and existing_metadata.get("sha256") == digest
                        and existing.get("project_id") == project
                    ):
                        return {
                            "id": existing["id"],
                            "project_id": existing.get("project_id"),
                            "file_name": existing["file_name"],
                            "file_type": existing.get("file_type"),
                            "metadata": _safe_media_metadata(existing_metadata),
                            "created_at": existing.get("created_at"),
                        }
                    raise HTTPException(status_code=409, detail="This upload identifier is already registered with different content.")
            except HTTPException:
                raise
            except (httpx.HTTPError, ValueError, KeyError, TypeError) as lookup_exc:
                logger.warning("Media asset conflict lookup failed: error_type=%s", type(lookup_exc).__name__)
                raise HTTPException(status_code=503, detail="The media library is temporarily unavailable.") from lookup_exc
        # Do not delete the Storage object here: a retry may safely complete it,
        # and an automatic delete could destroy an object already referenced elsewhere.
        logger.warning("Media asset registration failed: status_code=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="The uploaded file could not be registered in the library.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media asset registration failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The media library is temporarily unavailable.") from exc

    row = rows[0]
    return {
        "id": row.get("id", object_id),
        "project_id": row.get("project_id"),
        "file_name": row.get("file_name", safe_name),
        "file_type": row.get("file_type", detected_mime),
        "metadata": _safe_media_metadata(metadata),
        "created_at": row.get("created_at"),
    }
