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
    characters = list_characters(settings, owner_id, limit=100, offset=0)
    character = next(
        (item for item in characters if str(item.get("id")) == str(character_id)),
        None,
    )
    if character is None:
        raise HTTPException(status_code=404, detail="Character not found.")

    references = list_character_references(settings, owner_id, character_id)
    reference = next(
        (item for item in references if str(item.get("asset_id")) == str(reference_asset_id)),
        None,
    )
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
            category=(narration_row.get("metadata") or {}).get("category", "other"),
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
