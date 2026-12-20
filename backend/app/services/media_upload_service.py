import hashlib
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
from app.services.supabase_rest import service_role_headers
from app.services.authorship_policy import build_asset_provenance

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
_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9._:-]{8,128}$")
_MEDIA_SELECT = "id,project_id,file_name,file_type,created_at,metadata"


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
    headers = service_role_headers(settings.supabase_service_role_key or "", prefer=None)
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def _clean_filename(value: str) -> str:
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


def ensure_project_owned(settings: Settings, owner_id: str, project_id: str | None) -> UUID | None:
    """Validate an optional project link before any paid generation starts."""
    if project_id is None:
        return None
    try:
        owner_uuid = UUID(owner_id)
        project_uuid = UUID(project_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Project not found.") from exc
    if not _project_is_owned(settings, owner_uuid, project_uuid):
        raise HTTPException(status_code=404, detail="Project not found.")
    return project_uuid


def _rpc(settings: Settings, function: str, payload: dict, *, timeout: float = 12.0):
    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/{function}"
    with httpx.Client(timeout=timeout) as client:
        response = client.post(endpoint, json=payload, headers=_headers(settings, "application/json"))
        response.raise_for_status()
        data = response.json()
    if isinstance(data, list):
        return data
    if isinstance(data, bool):
        return [data]
    raise ValueError(f"Unexpected {function} response")


def _reserve_upload(settings: Settings, *, owner_id: UUID, idempotency_key: str,
                    fingerprint: str, object_path: str, file_name: str,
                    file_type: str, project_id: UUID | None, size: int,
                    category: str) -> dict:
    try:
        rows = _rpc(settings, "reserve_media_upload", {
            "p_owner_id": str(owner_id),
            "p_idempotency_key": idempotency_key,
            "p_fingerprint": fingerprint,
            "p_object_path": object_path,
            "p_file_name": file_name,
            "p_file_type": file_type,
            "p_project_id": str(project_id) if project_id else None,
            "p_size_bytes": size,
            "p_category": category,
        })
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (400, 409, 422) and "idempotency_key_conflict" in exc.response.text:
            raise HTTPException(status_code=409, detail="This idempotency key was already used for different file content.") from exc
        logger.warning("Media upload reservation failed: upstream_status=%s", exc.response.status_code)
        raise HTTPException(status_code=503, detail="Media upload reservation is temporarily unavailable.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media upload reservation failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media upload reservation is temporarily unavailable.") from exc
    if not rows or not isinstance(rows[0], dict):
        raise HTTPException(status_code=503, detail="Media upload reservation returned an invalid response.")
    return rows[0]


def _set_upload_state(settings: Settings, owner_id: UUID, idempotency_key: str, state: str,
                      *, media_asset_id: str | None = None, error_code: str | None = None,
                      lease_token: str | None = None) -> bool:
    try:
        rows = _rpc(settings, "set_media_upload_state", {
            "p_owner_id": str(owner_id),
            "p_idempotency_key": idempotency_key,
            "p_state": state,
            "p_media_asset_id": media_asset_id,
            "p_error_code": error_code,
            "p_lease_token": lease_token,
        })
        return bool(rows and rows[0] is True)
    except Exception as exc:
        logger.error("Media upload ledger update failed: error_type=%s", type(exc).__name__)
        return False


def _get_asset_by_storage_path(settings: Settings, owner_id: UUID, object_path: str) -> dict:
    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    try:
        with httpx.Client(timeout=8.0) as client:
            response = client.get(endpoint, params={
                "select": _MEDIA_SELECT, "owner_id": f"eq.{owner_id}",
                "storage_path": f"eq.{object_path}", "limit": "1",
            }, headers=_headers(settings))
            response.raise_for_status()
            rows = response.json()
        if isinstance(rows, list) and rows:
            from app.services.media_service import _public_asset
            return _public_asset(rows[0])
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media upload path lookup failed: error_type=%s", type(exc).__name__)
    raise HTTPException(status_code=503, detail="The stored media asset could not be read.")


def _get_asset(settings: Settings, owner_id: UUID, asset_id: str) -> dict:
    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    try:
        with httpx.Client(timeout=8.0) as client:
            response = client.get(endpoint, params={
                "select": _MEDIA_SELECT, "id": f"eq.{asset_id}",
                "owner_id": f"eq.{owner_id}", "limit": "1",
            }, headers=_headers(settings))
            response.raise_for_status()
            rows = response.json()
        if isinstance(rows, list) and rows:
            from app.services.media_service import _public_asset
            return _public_asset(rows[0])
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Completed media upload lookup failed: error_type=%s", type(exc).__name__)
    raise HTTPException(status_code=503, detail="The completed media upload could not be read.")


def _fingerprint(snapshot: BinaryIO, content_type: str, project_id: UUID | None) -> str:
    digest = hashlib.sha256()
    digest.update(content_type.encode("utf-8"))
    digest.update(b"\0")
    digest.update(str(project_id or "").encode("ascii"))
    digest.update(b"\0")
    snapshot.seek(0)
    for chunk in _chunks(snapshot):
        digest.update(chunk)
    snapshot.seek(0)
    return digest.hexdigest()


def upload_media(settings: Settings, owner_id: str, file_obj: BinaryIO, file_name: str,
                 content_type: str, project_id: str | None = None,
                 idempotency_key: str | None = None) -> dict:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media library is not configured.")
    try:
        verified_owner = UUID(owner_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="A valid user identity is required.") from exc
    if content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=415, detail="This media type is not supported.")
    if idempotency_key is None:
        idempotency_key = str(uuid4())
    if not isinstance(idempotency_key, str) or not _IDEMPOTENCY_RE.fullmatch(idempotency_key):
        raise HTTPException(status_code=400, detail="Idempotency-Key must be 8-128 safe characters.")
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
    try:
        extension, category = ALLOWED_TYPES[content_type]
        safe_name = _clean_filename(file_name)
        fingerprint = _fingerprint(snapshot, content_type, verified_project)
        proposed_path = f"{verified_owner}/uploads/{uuid4()}.{extension}"
        reservation = _reserve_upload(
            settings, owner_id=verified_owner, idempotency_key=idempotency_key,
            fingerprint=fingerprint, object_path=proposed_path, file_name=safe_name,
            file_type=content_type, project_id=verified_project, size=size, category=category,
        )
        if not reservation.get("created"):
            if reservation.get("state") == "completed" and reservation.get("media_asset_id"):
                return _get_asset(settings, verified_owner, str(reservation["media_asset_id"]))
            raise HTTPException(status_code=409, detail="An upload with this key is already in progress or needs recovery.")
        object_path = reservation.get("object_path")
        if not isinstance(object_path, str) or not object_path.startswith(f"{verified_owner}/uploads/"):
            raise HTTPException(status_code=503, detail="The upload reservation contains an invalid object path.")

        encoded_path = quote(object_path, safe="/")
        base = settings.supabase_url.rstrip("/")
        storage_url = f"{base}/storage/v1/object/{BUCKET}/{encoded_path}"
        try:
            with httpx.Client(timeout=httpx.Timeout(120.0, connect=5.0)) as client:
                snapshot.seek(0)
                stored = client.post(
                    storage_url,
                    content=_chunks(snapshot),
                    headers={**_headers(settings, content_type), "x-upsert": "false", "Content-Length": str(size)},
                )
                stored.raise_for_status()
                response = client.post(
                    f"{base}/rest/v1/media_assets",
                    params={"select": _MEDIA_SELECT, "on_conflict": "owner_id,storage_path"},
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
                            "provenance": build_asset_provenance(
                                str(verified_owner), "media_library", "uploaded",
                                rights_confirmed=False,
                            ),
                        },
                    },
                    headers={**_headers(settings, "application/json"), "Prefer": "resolution=ignore-duplicates,return=representation"},
                )
                response.raise_for_status()
                rows = response.json()
                if isinstance(rows, list) and rows:
                    from app.services.media_service import _public_asset
                    asset = _public_asset(rows[0])
                else:
                    asset = _get_asset_by_storage_path(settings, verified_owner, object_path)
                if asset.get("id"):
                    _set_upload_state(settings, verified_owner, idempotency_key, "completed",
                                      media_asset_id=str(asset["id"]))
                else:
                    _set_upload_state(settings, verified_owner, idempotency_key, "reconcile_required",
                                      error_code="metadata_id_missing")
                return asset
        except Exception as exc:
            _set_upload_state(settings, verified_owner, idempotency_key, "reconcile_required",
                              error_code=type(exc).__name__.lower()[:64])
            if isinstance(exc, HTTPException):
                raise
            if isinstance(exc, httpx.HTTPStatusError):
                logger.warning("Media upload failed: upstream_status=%s", exc.response.status_code)
            else:
                logger.warning("Media upload failed: error_type=%s", type(exc).__name__)
            raise HTTPException(status_code=502, detail="The media upload could not be completed; recovery has been queued.") from exc
    finally:
        snapshot.close()
