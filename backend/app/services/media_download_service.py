import logging
from pathlib import PurePosixPath
from urllib.parse import quote, urlsplit

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_library_service import _valid_uuid

logger = logging.getLogger(__name__)

SIGNED_DOWNLOAD_TTL_SECONDS = 300
ALLOWED_BUCKETS = {"studio-media", "studio-exports"}


def create_media_download_url(settings: Settings, owner_id: str, asset_id: str) -> dict:
    uid = _valid_uuid(owner_id, "account ID")
    asset = _valid_uuid(asset_id, "media asset ID")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")

    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Accept": "application/json",
    }
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets",
            headers=headers,
            params={
                "select": "id,owner_id,storage_path,metadata,archived_at",
                "id": f"eq.{asset}",
                "owner_id": f"eq.{uid}",
                "limit": "1",
            },
            timeout=12.0,
        )
        response.raise_for_status()
        rows = response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Media download authorization lookup failed: status_code=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="The media library could not authorize this download.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media download authorization lookup failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The media library is temporarily unavailable.") from exc

    if not isinstance(rows, list) or not rows:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    row = rows[0]
    if row.get("archived_at") is not None:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    metadata = row.get("metadata")
    if not isinstance(metadata, dict):
        metadata = {}
    bucket = metadata.get("bucket_id")
    object_path = row.get("storage_path")
    if bucket not in ALLOWED_BUCKETS or not isinstance(object_path, str):
        raise HTTPException(status_code=409, detail="This media asset is not ready for secure download.")

    path = PurePosixPath(object_path)
    if (
        path.is_absolute()
        or len(path.parts) < 2
        or path.parts[0] != uid
        or any(part in {"", ".", ".."} for part in path.parts)
        or path.as_posix() != object_path
        or "\\" in object_path
    ):
        raise HTTPException(status_code=403, detail="Media asset storage location is invalid.")

    encoded_path = quote(object_path, safe="/")
    sign_url = (
        f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/"
        f"{bucket}/{encoded_path}"
    )
    try:
        signed = httpx.post(
            sign_url,
            headers={**headers, "Content-Type": "application/json"},
            json={"expiresIn": SIGNED_DOWNLOAD_TTL_SECONDS},
            timeout=12.0,
        )
        signed.raise_for_status()
        payload = signed.json()
        signed_path = payload.get("signedURL") or payload.get("signedUrl") or payload.get("url")
        if not isinstance(signed_path, str) or not signed_path:
            raise ValueError("Storage did not return a signed download URL.")
        expected_prefix = "/object/sign/" + bucket + "/"
        base = urlsplit(settings.supabase_url.rstrip("/"))
        if signed_path.startswith("/"):
            parsed_signed = urlsplit(signed_path)
            if not signed_path.startswith(expected_prefix) or not parsed_signed.query or "token=" not in parsed_signed.query:
                raise ValueError("Storage returned an invalid signed download URL.")
            signed_url = settings.supabase_url.rstrip("/") + "/storage/v1" + signed_path
        elif signed_path.startswith("https://"):
            parsed_signed = urlsplit(signed_path)
            if (
                parsed_signed.scheme != "https"
                or parsed_signed.netloc != base.netloc
                or not parsed_signed.path.startswith("/storage/v1" + expected_prefix)
                or not parsed_signed.query
                or "token=" not in parsed_signed.query
            ):
                raise ValueError("Storage returned an invalid signed download URL.")
            signed_url = signed_path
        else:
            raise ValueError("Storage returned an invalid signed download URL.")
    except httpx.HTTPStatusError as exc:
        logger.warning("Storage signed-download failed: status_code=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="Media storage could not prepare the download.") from exc
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        logger.warning("Storage signed-download failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Media storage is temporarily unavailable.") from exc

    return {"signed_url": signed_url, "expires_in": SIGNED_DOWNLOAD_TTL_SECONDS}
