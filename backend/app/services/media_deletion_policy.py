"""Pure policy helpers for a future private-media deletion worker.

This module deliberately performs no database or Storage I/O. The durable
transaction/outbox and worker runtime remain separate release-gated work.
"""
from __future__ import annotations

import random
import re
import uuid
from dataclasses import dataclass
from enum import Enum
from pathlib import PurePosixPath


PRIVATE_MEDIA_BUCKET = "studio-media"
MAX_DELETE_ATTEMPTS = 8
RETRY_BASE_SECONDS = 30
RETRY_CAP_SECONDS = 6 * 60 * 60


class StorageDeleteOutcome(str, Enum):
    COMPLETED = "completed"
    RETRY = "retry"
    OPERATOR_ACTION = "operator_action"
    DEAD_LETTER = "dead_letter"


@dataclass(frozen=True)
class StorageDeleteDecision:
    outcome: StorageDeleteOutcome
    reason: str


def validate_media_object_path(owner_id: str, object_path: str) -> str:
    """Return a canonical object path or raise ValueError; never repairs paths."""
    try:
        canonical_owner = str(uuid.UUID(owner_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("invalid owner identifier") from exc

    if not isinstance(object_path, str) or not object_path:
        raise ValueError("empty object path")
    if "\x00" in object_path or "\\" in object_path:
        raise ValueError("invalid path characters")
    if any(ord(char) < 32 or ord(char) == 127 for char in object_path):
        raise ValueError("control character in path")
    if any(token in object_path for token in ("?", "#", "%2f", "%2F", "%5c", "%5C")):
        raise ValueError("encoded or URL path delimiter")
    if object_path.startswith("/"):
        raise ValueError("absolute path")

    parts = object_path.split("/")
    if len(parts) != 3 or any(part in ("", ".", "..") for part in parts):
        raise ValueError("non-canonical path")
    if parts[0] != canonical_owner or parts[1] != "uploads":
        raise ValueError("object is outside verified owner upload folder")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}\.[a-z0-9]{1,8}", parts[2]):
        raise ValueError("object filename is not server-generated")
    try:
        uuid.UUID(parts[2].rsplit(".", 1)[0])
    except ValueError as exc:
        raise ValueError("object filename is not a UUID") from exc

    normalized = str(PurePosixPath(object_path))
    if normalized != object_path:
        raise ValueError("path is not canonical")
    return normalized


def classify_storage_delete_status(status_code: int) -> StorageDeleteDecision:
    """Classify Storage DELETE response; 404 is idempotent success."""
    if status_code in (200, 204, 404):
        return StorageDeleteDecision(StorageDeleteOutcome.COMPLETED, "object_absent")
    if status_code in (408, 425, 429) or 500 <= status_code <= 599:
        return StorageDeleteDecision(StorageDeleteOutcome.RETRY, "transient_storage_failure")
    if status_code in (401, 403):
        return StorageDeleteDecision(StorageDeleteOutcome.OPERATOR_ACTION, "storage_permission_failure")
    if 400 <= status_code <= 499:
        return StorageDeleteDecision(StorageDeleteOutcome.DEAD_LETTER, "permanent_storage_rejection")
    return StorageDeleteDecision(StorageDeleteOutcome.OPERATOR_ACTION, "unexpected_storage_response")


def retry_delay_seconds(attempt: int, *, rng: random.Random | None = None) -> int:
    """Exponential full-jitter delay; attempt is 1-based and bounded."""
    if attempt < 1:
        raise ValueError("attempt must be >= 1")
    source = rng or random.SystemRandom()
    ceiling = min(RETRY_CAP_SECONDS, RETRY_BASE_SECONDS * (2 ** min(attempt - 1, 20)))
    return source.randint(0, ceiling)


def exhausted_attempts(attempt: int) -> bool:
    return attempt >= MAX_DELETE_ATTEMPTS
