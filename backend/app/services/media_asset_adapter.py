"""Canonical adapter for the account-owned public.media_assets contract.

This module emits only columns documented in the canonical schema snapshot.
It performs no network I/O and does not assume legacy bucket_id/object_path
columns exist. Callers must verify additional live NOT NULL constraints.
"""
from __future__ import annotations
from copy import deepcopy
from typing import Any
from uuid import UUID

IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}

def _require_uuid(value: str, field: str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(f"{field} must be a UUID") from exc

def canonical_media_asset_payload(*, owner_id: str, file_name: str, file_type: str,
                                  storage_path: str, project_id: str | None = None,
                                  metadata: dict[str, Any] | None = None,
                                  asset_id: str | None = None) -> dict[str, Any]:
    """Map a generated/uploaded asset to canonical media_assets columns."""
    owner = _require_uuid(owner_id, "owner_id")
    name = file_name.strip() if isinstance(file_name, str) else ""
    mime = file_type.strip().lower() if isinstance(file_type, str) else ""
    path = storage_path.strip() if isinstance(storage_path, str) else ""
    if not name or len(name) > 255:
        raise ValueError("file_name must contain 1..255 characters")
    if not mime or "/" not in mime or len(mime) > 127:
        raise ValueError("file_type must be a valid MIME type")
    if not path or path.startswith("/") or ".." in path.split("/"):
        raise ValueError("storage_path must be a relative object path")
    if not path.startswith(owner + "/"):
        raise ValueError("storage_path must be inside the owner's namespace")
    result: dict[str, Any] = {
        "owner_id": owner, "file_name": name, "file_type": mime,
        "storage_path": path,
        "metadata": deepcopy(metadata) if isinstance(metadata, dict) else {},
    }
    if project_id is not None:
        result["project_id"] = _require_uuid(project_id, "project_id")
    if asset_id is not None:
        result["id"] = _require_uuid(asset_id, "asset_id")
    return result

def validate_owned_image_reference(asset: dict[str, Any], owner_id: str) -> str:
    """Return storage_path only for an image owned by the requesting account."""
    owner = _require_uuid(owner_id, "owner_id")
    if not isinstance(asset, dict) or asset.get("owner_id") != owner:
        raise PermissionError("Media asset is not owned by the requesting account")
    file_type = asset.get("file_type")
    if not isinstance(file_type, str) or file_type.lower() not in IMAGE_MIME_TYPES:
        raise ValueError("Selected media asset is not a supported image")
    path = asset.get("storage_path")
    if not isinstance(path, str) or not path.startswith(owner + "/"):
        raise PermissionError("Media asset path is outside the owner's namespace")
    if path.startswith("/") or ".." in path.split("/"):
        raise ValueError("Invalid media asset storage path")
    return path
