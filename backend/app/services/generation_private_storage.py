"""HTTP adapter for the one private Supabase Storage bucket used by PWA Studio."""
from __future__ import annotations

import re
from typing import Iterable
from uuid import UUID

import httpx

from app.core.config import Settings
from app.services.media_upload_service import ALLOWED_TYPES, BUCKET, MAX_UPLOAD_BYTES, _headers

_OBJECT_PATH = re.compile(
    r"^(?P<owner>[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})/generated/"
    r"(?P<object>[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})\."
    r"(?P<extension>[a-z0-9]{2,5})$"
)


def _validated_path(bucket: str, object_path: str, content_type: str | None = None) -> str:
    if bucket != BUCKET or not isinstance(object_path, str):
        raise ValueError("private_media_path_rejected")
    match = _OBJECT_PATH.fullmatch(object_path)
    if not match:
        raise ValueError("private_media_path_rejected")
    try:
        UUID(match.group("owner"))
        UUID(match.group("object"))
    except ValueError as exc:
        raise ValueError("private_media_path_rejected") from exc
    if content_type is not None:
        allowed = ALLOWED_TYPES.get(content_type)
        if allowed is None or allowed[0] != match.group("extension"):
            raise ValueError("private_media_type_path_mismatch")
    return object_path


class SupabasePrivateStorageWriter:
    """Bounded server-side Storage writer; never creates public or signed URLs."""

    def __init__(self, settings: Settings):
        self._settings = settings

    def _base_url(self) -> str:
        if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
            raise RuntimeError("private_media_storage_not_configured")
        return self._settings.supabase_url.rstrip("/")

    def upload(
        self, *, bucket: str, object_path: str, content_type: str,
        size_bytes: int, chunks: Iterable[bytes],
    ) -> None:
        path = _validated_path(bucket, object_path, content_type)
        if not isinstance(size_bytes, int) or isinstance(size_bytes, bool) or not 1 <= size_bytes <= MAX_UPLOAD_BYTES:
            raise ValueError("private_media_size_rejected")
        from urllib.parse import quote
        url = f"{self._base_url()}/storage/v1/object/{BUCKET}/{quote(path, safe='/')}"
        headers = {
            **_headers(self._settings, content_type),
            "x-upsert": "false",
            "Content-Length": str(size_bytes),
        }
        with httpx.Client(timeout=httpx.Timeout(120.0, connect=5.0), follow_redirects=False) as client:
            response = client.post(url, content=chunks, headers=headers)
            response.raise_for_status()

    def delete_status(self, *, bucket: str, object_path: str) -> int:
        """Delete exactly one validated object and return status without response body."""
        path = _validated_path(bucket, object_path)
        from urllib.parse import quote
        url = f"{self._base_url()}/storage/v1/object/{BUCKET}/{quote(path, safe='/')}"
        with httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0), follow_redirects=False) as client:
            response = client.delete(url, headers=_headers(self._settings))
            return response.status_code

    def delete(self, *, bucket: str, object_path: str) -> None:
        status = self.delete_status(bucket=bucket, object_path=object_path)
        if status not in (200, 204, 404):
            raise RuntimeError("private_media_delete_failed")
