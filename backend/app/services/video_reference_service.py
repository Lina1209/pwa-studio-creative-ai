"""Private, owner-scoped image transfer for Kling video references.

The browser never receives a Storage URL or provider credential. The backend
reads the private object and passes base64 directly to the provider adapter.
"""
from __future__ import annotations

import base64
import logging
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_service import VISIBLE_ASSET_OR_FILTER
from app.services.supabase_rest import service_role_headers

logger = logging.getLogger(__name__)
BUCKET = "studio-media"
MAX_REFERENCE_IMAGE_BYTES = 30 * 1024 * 1024
_ALLOWED_MIME = {"image/jpeg", "image/png"}


def _private_path(value: object, owner_id: UUID) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    parts = value.split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise HTTPException(status_code=404, detail="Media asset not found.")
    path = PurePosixPath(value)
    if path.is_absolute() or len(path.parts) < 3 or path.parts[0] != str(owner_id):
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return "/".join(path.parts)


def _jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    if not data.startswith(b"\xff\xd8\xff"):
        return None
    index = 2
    sof_markers = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
    while index + 4 <= len(data):
        if data[index] != 0xFF:
            index += 1
            continue
        while index < len(data) and data[index] == 0xFF:
            index += 1
        if index >= len(data):
            break
        marker = data[index]
        index += 1
        if marker in {0xD8, 0xD9} or 0xD0 <= marker <= 0xD7:
            continue
        if index + 2 > len(data):
            break
        length = int.from_bytes(data[index:index + 2], "big")
        if length < 2 or index + length > len(data):
            break
        if marker in sof_markers and length >= 7:
            height = int.from_bytes(data[index + 3:index + 5], "big")
            width = int.from_bytes(data[index + 5:index + 7], "big")
            return width, height
        index += length
    return None


def _validate_image(data: bytes, mime_type: str) -> tuple[int, int]:
    if mime_type == "image/png":
        if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n") or data[12:16] != b"IHDR":
            raise HTTPException(status_code=415, detail="Reference image content does not match PNG.")
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
    elif mime_type == "image/jpeg":
        dimensions = _jpeg_dimensions(data)
        if dimensions is None:
            raise HTTPException(status_code=415, detail="Reference image content does not match JPEG.")
        width, height = dimensions
    else:
        raise HTTPException(status_code=415, detail="Kling accepts JPEG and PNG reference images only.")
    if width < 300 or height < 300 or width / height < 0.4 or width / height > 2.5:
        raise HTTPException(status_code=422, detail="Reference image dimensions or aspect ratio are not supported by Kling.")
    return width, height


def _read_private_object(settings: Settings, storage_path: str) -> bytes:
    base = settings.supabase_url.rstrip("/")
    url = f"{base}/storage/v1/object/authenticated/{BUCKET}/{quote(storage_path, safe='/')}"
    client = httpx.Client(timeout=httpx.Timeout(45.0, connect=5.0))
    try:
        upstream = client.send(
            client.build_request(
                "GET", url,
                headers=service_role_headers(settings.supabase_service_role_key or "", prefer=None),
            ),
            stream=True,
        )
        upstream.raise_for_status()
        raw_length = upstream.headers.get("content-length")
        if raw_length:
            try:
                declared = int(raw_length)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=502, detail="Private reference returned invalid metadata.") from exc
            if declared < 1 or declared > MAX_REFERENCE_IMAGE_BYTES:
                raise HTTPException(status_code=413, detail="Kling reference images must be no larger than 30 MB.")
        chunks = bytearray()
        for chunk in upstream.iter_bytes(1024 * 1024):
            if chunk:
                chunks.extend(chunk)
                if len(chunks) > MAX_REFERENCE_IMAGE_BYTES:
                    raise HTTPException(status_code=413, detail="Kling reference images must be no larger than 30 MB.")
        if not chunks:
            raise HTTPException(status_code=422, detail="Reference image is empty.")
        return bytes(chunks)
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        status = 404 if exc.response.status_code == 404 else 503
        logger.warning("Private video reference fetch failed: status=%s", exc.response.status_code)
        raise HTTPException(status_code=status, detail="Private reference image could not be read.") from exc
    except httpx.HTTPError as exc:
        logger.warning("Private video reference fetch failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Private reference image could not be read.") from exc
    finally:
        try:
            if "upstream" in locals():
                upstream.close()
        finally:
            client.close()


def load_private_video_references(
    settings: Settings, owner_id: str, asset_ids: list[str]
) -> list[dict]:
    """Return validated base64 references without exposing Storage paths or URLs."""
    try:
        owner = UUID(owner_id)
        ids = [str(UUID(value)) for value in asset_ids]
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="Valid owner and reference asset IDs are required.") from exc
    if len(ids) > 10 or len(set(ids)) != len(ids):
        raise HTTPException(status_code=422, detail="Select up to 10 unique reference images.")
    if not ids:
        return []
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Private media storage is not configured.")
    if not settings.supabase_url.startswith("https://"):
        raise HTTPException(status_code=503, detail="Private media storage must use HTTPS.")

    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            response = client.get(
                endpoint,
                params={
                    "select": "id,owner_id,storage_path,file_type",
                    "owner_id": f"eq.{owner}",
                    "id": f"in.({','.join(ids)})",
                    "or": VISIBLE_ASSET_OR_FILTER,
                    "limit": str(len(ids)),
                },
                headers=service_role_headers(settings.supabase_service_role_key, prefer=None),
            )
            response.raise_for_status()
            rows = response.json()
    except httpx.HTTPError as exc:
        logger.warning("Private video reference metadata lookup failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Private reference library is temporarily unavailable.") from exc

    by_id = {str(row.get("id")): row for row in rows if isinstance(row, dict)} if isinstance(rows, list) else {}
    if set(by_id) != set(ids):
        raise HTTPException(status_code=404, detail="One or more private reference images were not found.")
    result = []
    for asset_id in ids:
        row = by_id[asset_id]
        mime = row.get("file_type")
        if mime not in _ALLOWED_MIME:
            raise HTTPException(status_code=415, detail="Kling reference images must be JPEG or PNG.")
        path = _private_path(row.get("storage_path"), owner)
        data = _read_private_object(settings, path)
        width, height = _validate_image(data, mime)
        result.append({
            "asset_id": asset_id,
            "mime_type": mime,
            "base64": base64.b64encode(data).decode("ascii"),
            "width": width,
            "height": height,
        })
    return result
