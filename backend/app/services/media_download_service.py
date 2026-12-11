import logging
import re
from pathlib import PurePosixPath
from urllib.parse import quote
from typing import Iterator
from uuid import UUID

import httpx
from fastapi import HTTPException
from fastapi.responses import StreamingResponse

from app.core.config import Settings
from app.services.media_service import VISIBLE_ASSET_OR_FILTER
from app.services.supabase_rest import service_role_headers

logger = logging.getLogger(__name__)
BUCKET = "studio-media"
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024


def _storage_path_for_owner(value: object, owner_id: UUID) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    # Validate the raw segments before PurePosixPath normalizes "." and repeated slashes.
    raw_parts = value.split("/")
    if any(part in {"", ".", ".."} for part in raw_parts):
        raise HTTPException(status_code=404, detail="Media asset not found.")
    path = PurePosixPath(value)
    parts = path.parts
    if path.is_absolute() or len(parts) < 3 or parts[0] != str(owner_id):
        raise HTTPException(status_code=404, detail="Media asset not found.")
    if any(part in {"", ".", ".."} for part in parts):
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return "/".join(parts)


def download_media(settings: Settings, owner_id: str, asset_id: str) -> StreamingResponse:
    try:
        verified_owner = UUID(owner_id)
        verified_asset = UUID(asset_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Media asset not found.") from exc
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media library is not configured.")

    # The metadata lookup is explicitly owner-scoped. storage_path is internal only.
    endpoint = f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets"
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            response = client.get(
                endpoint,
                params={
                    "select": "id,owner_id,storage_path,file_name,file_type",
                    "id": f"eq.{verified_asset}",
                    "owner_id": f"eq.{verified_owner}",
                    "limit": "1",
                    "or": VISIBLE_ASSET_OR_FILTER,
                },
                headers=service_role_headers(settings.supabase_service_role_key or "", prefer=None),
            )
            response.raise_for_status()
            rows = response.json()
    except httpx.HTTPError as exc:
        logger.warning("Media download metadata lookup failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media download is temporarily unavailable.") from exc

    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    row = rows[0]
    object_path = _storage_path_for_owner(row.get("storage_path"), verified_owner)
    file_name = str(row.get("file_name") or "download")[:120]
    media_type = str(row.get("file_type") or "application/octet-stream")
    if not re.fullmatch(r"^[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+$", media_type):
        media_type = "application/octet-stream"
    encoded_path = quote(object_path, safe="/")
    storage_url = (
        f"{settings.supabase_url.rstrip('/')}/storage/v1/object/authenticated/"
        f"{BUCKET}/{encoded_path}"
    )

    client = httpx.Client(timeout=httpx.Timeout(120.0, connect=5.0))
    try:
        upstream = client.send(
            client.build_request("GET", storage_url, headers=service_role_headers(settings.supabase_service_role_key or "", prefer=None)),
            stream=True,
        )
        upstream.raise_for_status()
        raw_length = upstream.headers.get("content-length")
        if raw_length is not None:
            try:
                declared_length = int(raw_length)
            except (TypeError, ValueError):
                upstream.close()
                client.close()
                raise HTTPException(status_code=502, detail="Media download returned invalid metadata.")
            if declared_length < 0 or declared_length > MAX_DOWNLOAD_BYTES:
                upstream.close()
                client.close()
                raise HTTPException(status_code=413, detail="The media file exceeds the 50 MB download limit.")
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        client.close()
        status = 404 if exc.response.status_code == 404 else 503
        logger.warning("Media download rejected: upstream_status=%s", exc.response.status_code)
        raise HTTPException(status_code=status, detail="Media asset not found." if status == 404 else "Media download is temporarily unavailable.") from exc
    except httpx.HTTPError as exc:
        client.close()
        logger.warning("Media download request failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media download is temporarily unavailable.") from exc

    def stream() -> Iterator[bytes]:
        transferred = 0
        try:
            for chunk in upstream.iter_bytes(1024 * 1024):
                if chunk:
                    transferred += len(chunk)
                    if transferred > MAX_DOWNLOAD_BYTES:
                        logger.warning("Media download exceeded byte limit; stream terminated.")
                        raise HTTPException(status_code=413, detail="The media file exceeds the 50 MB download limit.")
                    yield chunk
        except httpx.HTTPError as exc:
            logger.warning("Media download stream failed: error_type=%s", type(exc).__name__)
            raise
        finally:
            upstream.close()
            client.close()

    # Proxy bytes through our API; no signed bearer URL reaches the browser.
    safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", file_name)[:100] or "download"
    encoded_name = quote(file_name, safe="")
    return StreamingResponse(
        stream(),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}"; filename*=UTF-8\'\'{encoded_name}',
            "Cache-Control": "private, no-store, max-age=0",
            "Pragma": "no-cache",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )
