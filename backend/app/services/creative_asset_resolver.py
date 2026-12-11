"""Resolve creative selections through the existing owner-scoped libraries.

This adapter deliberately creates no tables and performs no direct storage access.
It uses the same Character Library and Media Library service functions as the API.
"""
from fastapi import HTTPException

from app.core.config import Settings
from app.services.character_service import list_characters, list_character_references
from app.services.media_service import get_media
from app.services.creative_provider_contract import (
    CharacterSelection,
    CreativeRequest,
    OwnedAsset,
)


def _media_type(file_type: str | None) -> str:
    value = (file_type or "").lower()
    if value.startswith("image/"):
        return "image"
    if value.startswith("video/"):
        return "video"
    if value.startswith("audio/"):
        return "audio"
    return "unknown"


def resolve_creative_request(
    settings: Settings,
    owner_id: str,
    *,
    character_id: str,
    reference_asset_id: str,
    background_asset_id: str,
    idempotency_key: str,
    narration_text: str = "",
    narration_asset_id: str | None = None,
    voice_profile_id: str | None = None,
    output_format: str = "9:16",
) -> CreativeRequest:
    """Build a validated workflow request from existing private library records."""
    if not owner_id:
        raise HTTPException(status_code=401, detail="A valid user identity is required.")

    # Character and reference lookup are already scoped by the authenticated owner.
    # Follow the library's supported pagination instead of silently ignoring
    # characters beyond the first page.
    offset = 0
    character = None
    while True:
        page = list_characters(settings, owner_id, limit=100, offset=offset)
        character = next(
            (item for item in page if str(item.get("id")) == str(character_id)),
            None,
        )
        if character is not None or len(page) < 100:
            break
        offset += 100
    if character is None:
        raise HTTPException(status_code=404, detail="Character not found.")

    # Character references are paged separately; do not assume the first 50
    # linked images contain the requested reference.
    offset = 0
    reference = None
    while True:
        page = list_character_references(
            settings, owner_id, character_id, limit=50, offset=offset
        )
        reference = next(
            (item for item in page if str(item.get("asset_id")) == str(reference_asset_id)),
            None,
        )
        if reference is not None or len(page) < 50:
            break
        offset += 50
    if reference is None:
        raise HTTPException(status_code=404, detail="Private character reference not found.")

    # Fetch through Media Library to preserve owner scoping and its public metadata sanitizer.
    background = get_media(settings, owner_id, background_asset_id)
    background_metadata = background.get("metadata") if isinstance(background.get("metadata"), dict) else {}
    background_category = background_metadata.get("category") or "other"

    narration = None
    if narration_asset_id:
        narration_row = get_media(settings, owner_id, narration_asset_id)
        narration = OwnedAsset(
            asset_id=str(narration_row.get("id")),
            owner_id=owner_id,
            media_type=_media_type(narration_row.get("file_type")),
            category=(narration_row.get("metadata") if isinstance(narration_row.get("metadata"), dict) else {}).get("category", "other"),
        )

    return CreativeRequest(
        owner_id=owner_id,
        character=CharacterSelection(
            character_id=str(character_id),
            owner_id=owner_id,
            reference_asset_id=str(reference_asset_id),
        ),
        reference_asset=OwnedAsset(
            asset_id=str(reference_asset_id),
            owner_id=owner_id,
            media_type=_media_type(reference.get("file_type")),
            category="reference",
        ),
        background_asset=OwnedAsset(
            asset_id=str(background.get("id")),
            owner_id=owner_id,
            media_type=_media_type(background.get("file_type")),
            category=str(background_category),
        ),
        narration_asset=narration,
        narration_text=narration_text,
        voice_profile_id=voice_profile_id,
        output_format=output_format,
        idempotency_key=idempotency_key,
    )
