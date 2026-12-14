"""Build provider payloads from validated, owner-scoped video preparation data.

This layer performs no provider request, billing, queue mutation, or persistence.
Private reference bytes exist only in process memory for the immediate hand-off.
"""
from __future__ import annotations

from fastapi import HTTPException

from app.core.config import Settings
from app.services.kling_video_provider import Kling4OmniProvider
from app.services.video_reference_service import load_private_video_references


def build_kling_video_payload(
    settings: Settings,
    prepared: dict,
    *,
    idempotency_key: str,
) -> dict:
    if not isinstance(prepared, dict) or prepared.get("status") != "prepared":
        raise HTTPException(status_code=422, detail="A validated video preparation record is required.")
    owner_id = prepared.get("owner_id")
    brief = prepared.get("brief")
    references = prepared.get("reference_assets", [])
    if not isinstance(owner_id, str) or not isinstance(brief, dict) or not isinstance(references, list):
        raise HTTPException(status_code=422, detail="The prepared video request is incomplete.")
    asset_ids = []
    for item in references:
        if not isinstance(item, dict) or not isinstance(item.get("asset_id"), str):
            raise HTTPException(status_code=422, detail="The prepared reference asset list is invalid.")
        asset_ids.append(item["asset_id"])

    prompt = brief.get("prompt")
    if not isinstance(prompt, str):
        raise HTTPException(status_code=422, detail="The prepared video prompt is missing.")
    prompt_parts = [prompt.strip()]
    storyboard = brief.get("storyboard")
    if isinstance(storyboard, str) and storyboard.strip():
        prompt_parts.append("Storyboard and scene order: " + storyboard.strip())
    character = prepared.get("character")
    if isinstance(character, dict):
        character_name = str(character.get("name") or "selected character")[:80]
        appearance = str(character.get("appearance_notes") or character.get("description") or "")[:2000]
        prompt_parts.append(
            f"Character continuity: preserve the identity and recognizable appearance of {character_name}. {appearance}".strip()
        )
    private_references = load_private_video_references(settings, owner_id, asset_ids)
    if private_references:
        prompt_parts.append(
            "Visual reference roles: use @image_1 as the primary identity and appearance reference; "
            "preserve the same recognizable character across the entire video. "
            "Use additional @image_N references as supporting views and details."
        )
    request = {
        "prompt": "\n\n".join(prompt_parts),
        "duration_seconds": brief.get("duration_seconds", 10),
        "resolution": brief.get("resolution", "1080p"),
        "aspect_ratio": brief.get("aspect_ratio", "16:9"),
        "reference_images": private_references,
    }
    return Kling4OmniProvider(settings).build_payload(
        request, idempotency_key=idempotency_key
    )
