"""Strict allowlist for future private media uploads.

This module validates request metadata only. It does not inspect file bytes and
must not be treated as malware scanning or proof of a file's real format.
"""
from dataclasses import dataclass
from pathlib import PurePath
from uuid import UUID, uuid4


MAX_MEDIA_UPLOAD_BYTES = 100 * 1024 * 1024

# Keep aligned with the private studio-media bucket allowlist.
ALLOWED_MEDIA_TYPES = {
    "image/jpeg": {".jpg", ".jpeg"},
    "image/png": {".png"},
    "image/webp": {".webp"},
    "image/gif": {".gif"},
    "audio/mpeg": {".mp3"},
    "audio/mp4": {".m4a", ".mp4"},
    "audio/wav": {".wav"},
    "audio/ogg": {".ogg"},
    "audio/webm": {".webm"},
    "video/mp4": {".mp4"},
    "video/webm": {".webm"},
    "video/quicktime": {".mov"},
}


@dataclass(frozen=True)
class ValidatedMediaUpload:
    media_type: str
    extension: str
    size_bytes: int
    storage_path: str


def validate_media_upload(
    *, user_id: str, filename: str, content_type: str, size_bytes: int
) -> ValidatedMediaUpload:
    """Validate upload metadata and generate a server-owned object key."""
    try:
        owner_id = str(UUID(user_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("A valid authenticated user ID is required.") from exc

    if not isinstance(filename, str) or not filename.strip() or len(filename) > 255:
        raise ValueError("A valid filename is required.")
    # Only inspect the final suffix; never use the supplied name as an object key.
    extension = PurePath(filename.replace("\\", "/").split("/")[-1]).suffix.lower()
    if not extension:
        raise ValueError("The file must have an allowed extension.")

    if not isinstance(content_type, str):
        raise ValueError("An allowed media content type is required.")
    normalized_type = content_type.split(";", 1)[0].strip().lower()
    allowed_extensions = ALLOWED_MEDIA_TYPES.get(normalized_type)
    if allowed_extensions is None or extension not in allowed_extensions:
        raise ValueError("The file extension and media type are not allowed together.")

    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes < 1:
        raise ValueError("The file size must be a positive integer.")
    if size_bytes > MAX_MEDIA_UPLOAD_BYTES:
        raise ValueError("The file exceeds the 100 MiB upload limit.")

    # Ignore user-controlled path and filename components.
    storage_path = f"{owner_id}/{uuid4().hex}{extension}"
    return ValidatedMediaUpload(
        media_type=normalized_type,
        extension=extension,
        size_bytes=size_bytes,
        storage_path=storage_path,
    )
