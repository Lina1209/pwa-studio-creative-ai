"""Safe preparation primitives for future asynchronous video providers.

This module validates owner-scoped inputs only. It deliberately does not create
jobs, reserve money, call providers, or mutate storage.
"""
from __future__ import annotations

from typing import Literal, Protocol
from uuid import UUID

from fastapi import HTTPException

from app.core.config import Settings
from app.schemas import VideoGenerationPrepareRequest
from app.services.character_service import _owned_character, _request
from app.services.media_upload_service import ensure_project_owned

ALLOWED_REFERENCE_MIME_TYPES = {"image/png", "image/jpeg"}

VideoJobState = Literal[
    "quoted", "reserved", "submitted", "processing",
    "succeeded", "failed", "uncertain",
]

# Explicit state transitions keep future queue workers and webhook handlers
# from regressing a job or accidentally reopening a terminal result.
VIDEO_JOB_TRANSITIONS: dict[str, set[str]] = {
    "quoted": {"reserved", "failed"},
    "reserved": {"submitted", "failed", "uncertain"},
    "submitted": {"processing", "succeeded", "failed", "uncertain"},
    "processing": {"succeeded", "failed", "uncertain"},
    "uncertain": {"processing", "succeeded", "failed"},
    "succeeded": set(),
    "failed": set(),
}


def transition_video_job_state(current: str, target: str) -> str:
    """Validate a normalized job transition; repeated events are idempotent."""
    if current not in VIDEO_JOB_TRANSITIONS or target not in VIDEO_JOB_TRANSITIONS:
        raise HTTPException(status_code=422, detail="Unknown video generation job state.")
    if current == target:
        return current
    if target not in VIDEO_JOB_TRANSITIONS[current]:
        raise HTTPException(status_code=409, detail="Invalid video generation job state transition.")
    return target



class VideoProvider(Protocol):
    """Provider adapter contract; implementations must remain server-side."""

    provider_name: str

    def capabilities(self) -> dict:
        """Return verified duration, aspect-ratio, resolution and format limits."""

    def submit(self, request: dict, *, idempotency_key: str) -> dict:
        """Submit one already-authorized job and return an opaque provider job ID."""

    def get_status(self, provider_job_id: str) -> dict:
        """Return a normalized provider state without exposing credentials."""


def _uuid(value: str, label: str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"A valid {label} ID is required.") from exc


def prepare_video_request(
    settings: Settings,
    owner_id: str,
    payload: VideoGenerationPrepareRequest,
) -> dict:
    """Validate ownership, consent declarations and media types before quoting."""
    owner = _uuid(owner_id, "account")
    verified_project_id = ensure_project_owned(settings, owner, str(payload.project_id) if payload.project_id else None)
    if not payload.rights_confirmed:
        raise HTTPException(status_code=403, detail="Confirm that you have the rights to use this prompt and its materials.")
    if payload.uses_real_person and not payload.likeness_consent_confirmed:
        raise HTTPException(status_code=403, detail="Explicit likeness consent is required for an identifiable real person.")
    if payload.voice_profile_id and not payload.voice_consent_confirmed:
        raise HTTPException(status_code=403, detail="Explicit voice consent is required for the selected voice profile.")

    asset_ids = [_uuid(value, "reference asset") for value in payload.reference_asset_ids]
    if len(set(asset_ids)) != len(asset_ids):
        raise HTTPException(status_code=422, detail="Duplicate reference asset IDs are not allowed.")

    character = None
    if payload.character_id:
        character_id = _uuid(payload.character_id, "character")
        character = _owned_character(settings, owner, character_id)
        if character.get("is_archived"):
            raise HTTPException(status_code=409, detail="Archived characters cannot be used for new video jobs.")

    assets = []
    if asset_ids:
        rows = _request(settings, "GET", "media_assets", params={
            "select": "id,file_name,file_type,owner_id",
            "owner_id": f"eq.{owner}",
            "id": f"in.({','.join(asset_ids)})",
            "limit": str(len(asset_ids)),
        })
        by_id = {str(row.get("id")): row for row in rows if isinstance(row, dict)}
        if set(by_id) != set(asset_ids):
            raise HTTPException(status_code=404, detail="One or more private reference assets were not found.")
        if any(str(row.get("file_type", "")).lower() not in ALLOWED_REFERENCE_MIME_TYPES for row in by_id.values()):
            raise HTTPException(status_code=415, detail="Video character references must be image assets.")
        assets = [
            {"asset_id": asset_id, "file_name": by_id[asset_id].get("file_name"),
             "mime_type": by_id[asset_id].get("file_type")}
            for asset_id in asset_ids
        ]

    if character and asset_ids:
        linked = _request(settings, "GET", "character_media_references", params={
            "select": "asset_id", "owner_id": f"eq.{owner}",
            "character_id": f"eq.{character['id']}",
            "asset_id": f"in.({','.join(asset_ids)})",
            "limit": str(len(asset_ids)),
        })
        linked_ids = {str(row.get("asset_id")) for row in linked if isinstance(row, dict)}
        if linked_ids != set(asset_ids):
            raise HTTPException(status_code=403, detail="Every selected reference must be attached to the selected character.")

    return {
        "status": "prepared",
        "provider_submission_enabled": False,
        "owner_id": owner,
        "project_id": str(verified_project_id) if verified_project_id else None,
        "brief": {
            "prompt": payload.prompt.strip(),
            "storyboard": payload.storyboard.strip() if payload.storyboard else None,
            "aspect_ratio": payload.aspect_ratio,
            "duration_seconds": payload.duration_seconds,
            "resolution": payload.resolution,
            "frame_rate": payload.frame_rate,
        },
        "character": ({
            "id": str(character["id"]),
            "name": character.get("name"),
            "description": character.get("description"),
            "appearance_notes": character.get("appearance_notes"),
        } if character else None),
        "reference_assets": assets,
        "consent": {
            "rights_confirmed": payload.rights_confirmed,
            "uses_real_person": payload.uses_real_person,
            "likeness_consent_confirmed": payload.likeness_consent_confirmed,
            "voice_profile_selected": bool(payload.voice_profile_id),
            "voice_consent_confirmed": payload.voice_consent_confirmed,
        },
    }
