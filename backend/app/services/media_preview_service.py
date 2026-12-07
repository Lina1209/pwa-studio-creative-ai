"""Authenticated, owner-scoped streaming preview for private media assets."""
import logging
import re
from pathlib import PurePosixPath
from urllib.parse import quote
from uuid import UUID

import httpx
from fastapi import HTTPException
from fastapi.responses import StreamingResponse, Response

from app.core.config import Settings
from app.services.media_service import VISIBLE_ASSET_OR_FILTER
from app.services.supabase_rest import service_role_headers

logger = logging.getLogger(__name__)
BUCKET = "studio-media"
MAX_PREVIEW_BYTES = 50 * 1024 * 1024
ALLOWED_PREVIEW_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif", "audio/mpeg", "audio/mp4", "audio/wav", "audio/ogg", "audio/webm", "video/mp4", "video/webm", "video/quicktime"}
_RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _safe_path(value: object, owner_id: UUID) -> str:
    if not isinstance(value, str) or not value or "\\" in value:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    path = PurePosixPath(value)
    if path.is_absolute() or len(path.parts) < 3 or path.parts[0] != str(owner_id):
        raise HTTPException(status_code=404, detail="Media asset not found.")
    if any(part in {"", ".", ".."} for part in path.parts):
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return "/".join(path.parts)


def _parse_range(value: str | None) -> str | None:
    """Validate one byte range and preserve its semantics for the Storage origin.

    Open-ended and suffix ranges must be resolved by Storage because only it
    knows the object's actual length. The response-size guard caps proxied bytes.
    """
    if value is None:
        return None
    normalized = value.strip()
    match = _RANGE_RE.fullmatch(normalized)
    if not match or (not match.group(1) and not match.group(2)):
        raise HTTPException(status_code=416, detail="Invalid byte range.")

    first, last = match.groups()
    # Bound decimal input before int() so hostile multi-thousand-digit Range
    # headers produce a controlled 416 instead of an uncaught ValueError.
    if len(first) > 20 or len(last) > 20:
        raise HTTPException(status_code=416, detail="Requested byte range is not satisfiable.")
    if first:
        start = int(first)
        if last:
            end = int(last)
            if end < start or end - start + 1 > MAX_PREVIEW_BYTES:
                raise HTTPException(status_code=416, detail="Requested byte range is not satisfiable.")
    else:
        suffix_length = int(last)
        if suffix_length <= 0 or suffix_length > MAX_PREVIEW_BYTES:
            raise HTTPException(status_code=416, detail="Requested byte range is not satisfiable.")
    return normalized


def preview_media(settings: Settings, owner_id: str, asset_id: str, range_header: str | None = None):
    try:
        owner = UUID(owner_id)
        asset = UUID(asset_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Media asset not found.") from exc
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media library is not configured.")
    base = settings.supabase_url.rstrip("/")
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            result = client.get(
                f"{base}/rest/v1/media_assets",
                params={"select":"id,storage_path,file_type", "id":f"eq.{asset}",
                        "owner_id":f"eq.{owner}", "limit":"1", "or":VISIBLE_ASSET_OR_FILTER},
                headers=service_role_headers(settings.supabase_service_role_key, prefer=None),
            )
            result.raise_for_status()
            rows = result.json()
    except httpx.HTTPError as exc:
        logger.warning("Media preview metadata lookup failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media preview is temporarily unavailable.") from exc
    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    row = rows[0]
    path = _safe_path(row.get("storage_path"), owner)
    mime = row.get("file_type")
    if not isinstance(mime, str) or mime not in ALLOWED_PREVIEW_TYPES:
        raise HTTPException(status_code=415, detail="This media type cannot be previewed.")
    encoded = quote(path, safe="/")
    url = f"{base}/storage/v1/object/authenticated/{BUCKET}/{encoded}"
    headers = service_role_headers(settings.supabase_service_role_key, prefer=None)
    requested = _parse_range(range_header)
    if requested:
        headers["Range"] = requested
    client = httpx.Client(timeout=httpx.Timeout(120.0, connect=5.0))
    try:
        upstream = client.send(client.build_request("GET", url, headers=headers), stream=True)
        if upstream.status_code not in (200, 206, 416):
            upstream.raise_for_status()
        if upstream.status_code == 416:
            response_headers = {"Content-Range": upstream.headers.get("content-range", f"bytes */{MAX_PREVIEW_BYTES}"),
                                "Cache-Control":"private, no-store"}
            upstream.close()
            client.close()
            return Response(status_code=416, headers=response_headers)
        # Never return a full 200 response to a client that requested a byte range.
        # This can happen if an upstream proxy silently ignores the Range header.
        if requested and (upstream.status_code != 206 or not upstream.headers.get("content-range")):
            upstream.close()
            client.close()
            raise HTTPException(status_code=502, detail="Media storage did not honor the requested byte range.")
        raw_length = upstream.headers.get("content-length")
        if raw_length:
            length = int(raw_length)
            if length < 0 or length > MAX_PREVIEW_BYTES:
                upstream.close()
                client.close()
                raise HTTPException(status_code=413, detail="The media file exceeds the 50 MB preview limit.")
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        client.close()
        status = 404 if exc.response.status_code == 404 else 503
        logger.warning("Media preview upstream rejected: status=%s", exc.response.status_code)
        raise HTTPException(status_code=status, detail="Media asset not found." if status == 404 else "Media preview is temporarily unavailable.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        client.close()
        logger.warning("Media preview upstream failed: %s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media preview is temporarily unavailable.") from exc

    def body():
        transferred = 0
        try:
            for chunk in upstream.iter_bytes(1024 * 1024):
                if chunk:
                    transferred += len(chunk)
                    if transferred > MAX_PREVIEW_BYTES:
                        raise RuntimeError("Media preview exceeded the byte limit.")
                    yield chunk
        finally:
            upstream.close()
            client.close()

    response_headers = {
        "Accept-Ranges":"bytes",
        "Cache-Control":"private, no-store, max-age=0",
        "X-Content-Type-Options":"nosniff",
        "Content-Disposition":"inline",
        "Referrer-Policy":"no-referrer",
    }
    for key in ("content-length", "content-range"):
        if key in upstream.headers:
            response_headers[key.title()] = upstream.headers[key]
    return StreamingResponse(body(), status_code=upstream.status_code, media_type=mime, headers=response_headers)
