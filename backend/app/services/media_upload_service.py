import logging
import re
import tempfile
from pathlib import Path
from typing import BinaryIO
from urllib.parse import quote
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings

logger = logging.getLogger(__name__)
BUCKET = "studio-media"
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
ALLOWED_TYPES = {
    "image/jpeg": ("jpg", "image"),
    "image/png": ("png", "image"),
    "image/webp": ("webp", "image"),
    "image/gif": ("gif", "image"),
    "audio/mpeg": ("mp3", "audio"),
    "audio/mp4": ("m4a", "audio"),
    "audio/wav": ("wav", "audio"),
    "audio/ogg": ("ogg", "audio"),
    "audio/webm": ("webm", "audio"),
    "video/mp4": ("mp4", "video"),
    "video/webm": ("webm", "video"),
    "video/quicktime": ("mov", "video"),
}


def _chunks(file_obj: BinaryIO, chunk_size: int = 1024 * 1024):
    while True:
        chunk = file_obj.read(chunk_size)
        if not chunk:
            break
        if not isinstance(chunk, bytes):
            raise ValueError("Upload stream returned a non-byte chunk")
        yield chunk


def _snapshot_and_validate(file_obj: BinaryIO, content_type: str):
    """Copy the upload once, then validate and upload that exact immutable snapshot."""
    snapshot = tempfile.SpooledTemporaryFile(max_size=2 * 1024 * 1024, mode="w+b")
    size = 0
    try:
        file_obj.seek(0)
        while True:
            chunk = file_obj.read(1024 * 1024)
            if not chunk:
                break
            if not isinstance(chunk, bytes):
                raise HTTPException(status_code=400, detail="The uploaded file stream is invalid.")
            size += len(chunk)
            if size > MAX_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="The file exceeds the 50 MB upload limit.")
            snapshot.write(chunk)
        if size < 1:
            raise HTTPException(status_code=400, detail="The uploaded file is empty.")
        snapshot.seek(0)
        _validate_signature(snapshot, content_type)
        snapshot.seek(0)
        return snapshot, size
    except Exception:
        snapshot.close()
        raise


def _headers(settings: Settings, content_type: str | None = None) -> dict[str, str]:
    key = settings.supabase_service_role_key or ""
    headers = {"apikey": key}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _clean_filename(value: str) -> str:
    # The original name is display-only; object paths are generated independently.
    name = Path(value.replace("\\", "/")).name
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    name = name[:120]
    return name or "upload"


def _validate_signature(file_obj: BinaryIO, content_type: str) -> None:
    file_obj.seek(0)
    head = file_obj.read(32)
    file_obj.seek(0)
    valid = False
    if content_type == "image/jpeg":
        valid = head.startswith(b"\xff\xd8\xff")
    elif content_type == "image/png":
        valid = head.startswith(b"\x89PNG\r\n\x1a\n")
    elif content_type == "image/webp":
        valid = len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    elif content_type == "image/gif":
        valid = head.startswith((b"GIF87a", b"GIF89a"))
    elif content_type == "audio/mpeg":
        valid = head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)
    elif content_type == "audio/wav":
        valid = len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    elif content_type == "audio/ogg":
        valid = head.startswith(b"OggS")
    elif content_type in {"audio/mp4", "video/mp4", "video/quicktime"}:
        valid = len(head) >= 12 and head[4:8] == b"ftyp"
        if content_type == "video/quicktime":
            valid = valid and head[8:12] == b"qt  "
    elif content_type in {"audio/webm", "video/webm"}:
        valid = head.startswith(b"\x1a\x45\xdf\xa3")
    if not valid:
        raise HTTPException(status_code=415, detail="File content does not match the declared media type.")


def _project_is_owned(settings: Settings, owner_id: UUID, project_id: UUID) -> bool:
    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/projects"
    try:
        with httpx.Client(timeout=8.0) as client:
            response = client.get(
                endpoint,
                params={"select": "id", "id": f"eq.{project_id}", "owner_id": f"eq.{owner_id}", "limit": "1"},
                headers=_headers(settings),
            )
            response.raise_for_status()
            rows = response.json()
            return isinstance(rows, list) and bool(rows)
    except httpx.HTTPError as exc:
        logger.warning("Media project ownership check failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media library is temporarily unavailable.") from exc


def upload_media(settings: Settings, owner_id: str, file_obj: BinaryIO, file_name: str,
                 content_type: str, project_id: str | None = None) -> dict:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media library is not configured.")
    try:
        verified_owner = UUID(owner_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="A valid user identity is required.") from exc
    if content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="This media type is not supported.")
    # Fast preflight for ordinary seekable uploads; the bounded snapshot below
    # remains authoritative and protects against changing or misleading streams.
    try:
        file_obj.seek(0, 2)
        declared_size = file_obj.tell()
        file_obj.seek(0)
    except (AttributeError, OSError):
        declared_size = None
    if declared_size is not None and declared_size > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="The file exceeds the 50 MB upload limit.")
    verified_project = None
    if project_id:
        try:
            verified_project = UUID(project_id)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=404, detail="Project not found.") from exc
        if not _project_is_owned(settings, verified_owner, verified_project):
            raise HTTPException(status_code=404, detail="Project not found.")

    snapshot, size = _snapshot_and_validate(file_obj, content_type)
    extension, category = ALLOWED_TYPES[content_type]
    safe_name = _clean_filename(file_name)
    object_path = f"{verified_owner}/uploads/{uuid4()}.{extension}"
    encoded_path = quote(object_path, safe="/")
    base = settings.supabase_url.rstrip("/")
    storage_url = f"{base}/storage/v1/object/{BUCKET}/{encoded_path}"
    try:
        with httpx.Client(timeout=httpx.Timeout(120.0, connect=5.0)) as client:
            snapshot.seek(0)
            try:
                stored = client.post(
                    storage_url,
                    content=_chunks(snapshot),
                    headers={**_headers(settings, content_type), "x-upsert": "false", "Content-Length": str(size)},
                )
                stored.raise_for_status()
            except Exception:
                # A timeout/disconnect can happen after Storage accepted the
                # object. DELETE is idempotent and prevents an untracked orphan.
                try:
                    cleanup = client.delete(storage_url, headers=_headers(settings))
                    cleanup.raise_for_status()
                except Exception:
                    logger.error("Media upload compensation failed after Storage error; orphan cleanup is required.")
                raise
            try:
                response = client.post(
                    f"{base}/rest/v1/media_assets",
                    params={"select": "id,project_id,file_name,file_type,created_at,metadata"},
                    json={
                        "owner_id": str(verified_owner),
                        "project_id": str(verified_project) if verified_project else None,
                        "file_name": safe_name,
                        "file_type": content_type,
                        "storage_path": object_path,
                        "metadata": {
                            "size_bytes": size,
                            "category": category,
                            "moderation_status": "pending",
                        },
                    },
                    headers={**_headers(settings, "application/json"), "Prefer": "return=representation"},
                )
                response.raise_for_status()
                rows = response.json()
                if not isinstance(rows, list) or not rows:
                    raise ValueError("Media metadata insert returned no row")
                from app.services.media_service import _public_asset
                return _public_asset(rows[0])
            except Exception:
                # Compensate for an object upload whose metadata insert failed.
                try:
                    deleted = client.delete(storage_url, headers=_headers(settings))
                    deleted.raise_for_status()
                except Exception:
                    logger.error("Media upload compensation failed; orphan cleanup is required.")
                raise
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        logger.warning("Media upload failed: upstream_status=%s", status)
        raise HTTPException(status_code=502, detail="The media upload could not be completed.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media upload failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="The media upload could not be completed.") from exc
    except Exception as exc:
        logger.warning("Media upload failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="The media upload could not be completed.") from exc
    finally:
        snapshot.close()
