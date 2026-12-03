"""Private Supabase Storage adapter for validated generation outputs.

Only writes deterministic SHA-256-addressed objects to the existing private
studio-media bucket. No public URL is created or returned.
"""
from __future__ import annotations

import hashlib
import re
from typing import Callable
from urllib.parse import quote

import httpx

from app.core.config import Settings
from app.services.generation_output_persistence import PrivateStorageReceipt
from app.services.supabase_rest import service_role_headers


class SupabaseGenerationStorageError(RuntimeError):
    """Private generation object could not be stored safely."""


_ALLOWED = {
    "image/png": ("png", 25 * 1024 * 1024),
    "image/jpeg": ("jpg", 25 * 1024 * 1024),
    "image/gif": ("gif", 25 * 1024 * 1024),
    "image/webp": ("webp", 25 * 1024 * 1024),
    "audio/mpeg": ("mp3", 100 * 1024 * 1024),
    "audio/wav": ("wav", 100 * 1024 * 1024),
    "audio/ogg": ("ogg", 100 * 1024 * 1024),
    "audio/webm": ("webm", 100 * 1024 * 1024),
    "video/mp4": ("mp4", 500 * 1024 * 1024),
    "video/webm": ("webm", 500 * 1024 * 1024),
    "video/quicktime": ("mov", 500 * 1024 * 1024),
}
_KEY = re.compile(
    r"^generated/(?P<owner>[A-Za-z0-9_-]{1,128})/"
    r"(?P<job>[A-Za-z0-9_-]{1,128})/"
    r"(?P<digest>[0-9a-f]{64})\.(?P<extension>[a-z0-9]{2,8})$"
)


class SupabasePrivateGenerationObjectStore:
    """Implements PrivateGenerationObjectStore using server-only credentials."""

    BUCKET = "studio-media"

    def __init__(
        self,
        settings: Settings,
        *,
        request: Callable[..., httpx.Response] | None = None,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not 1 <= timeout_seconds <= 300:
            raise ValueError("timeout_seconds must be between 1 and 300")
        self._settings = settings
        self._request = request or httpx.request
        self._timeout = timeout_seconds

    def put_private(
        self, *, storage_key: str, content: bytes, mime_type: str,
        idempotency_key: str,
    ) -> PrivateStorageReceipt:
        if not isinstance(content, bytes) or not content:
            raise SupabaseGenerationStorageError("generation object content is empty")
        if not isinstance(idempotency_key, str) or not idempotency_key.strip():
            raise SupabaseGenerationStorageError("generation object idempotency key is required")
        if not isinstance(storage_key, str):
            raise SupabaseGenerationStorageError("generation object key is invalid")
        match = _KEY.fullmatch(storage_key)
        if match is None:
            raise SupabaseGenerationStorageError("generation object key is not canonical")
        mime = mime_type.strip().lower() if isinstance(mime_type, str) else ""
        spec = _ALLOWED.get(mime)
        if spec is None or spec[0] != match.group("extension"):
            raise SupabaseGenerationStorageError("generation object MIME type is not allowed")
        if len(content) > spec[1]:
            raise SupabaseGenerationStorageError("generation object exceeds the bucket size policy")
        digest = hashlib.sha256(content).hexdigest()
        if digest != match.group("digest"):
            raise SupabaseGenerationStorageError("generation object digest does not match its key")
        if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
            raise SupabaseGenerationStorageError("private generation storage is not configured")

        base = self._settings.supabase_url.rstrip("/")
        encoded_key = quote(storage_key, safe="/")
        url = f"{base}/storage/v1/object/{self.BUCKET}/{encoded_key}"
        headers = service_role_headers(
            self._settings.supabase_service_role_key, prefer=None,
        )
        headers.update({
            "Content-Type": mime,
            "x-upsert": "true",
            "Cache-Control": "private, max-age=0, no-store",
        })
        try:
            response = self._request(
                "POST", url, content=content, headers=headers,
                timeout=self._timeout,
            )
        except Exception as exc:
            raise SupabaseGenerationStorageError(
                "private generation storage request failed"
            ) from exc
        if response.status_code not in {200, 201}:
            # Never surface provider/storage response bodies; they may contain
            # internal paths or sensitive diagnostics.
            raise SupabaseGenerationStorageError(
                f"private generation storage rejected upload (HTTP {response.status_code})"
            )
        return PrivateStorageReceipt(
            storage_key=storage_key, sha256=digest,
            size_bytes=len(content), mime_type=mime,
        )
