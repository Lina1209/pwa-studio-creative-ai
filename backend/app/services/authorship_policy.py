"""Fail-closed provenance and publication policy shared by studio modules.

This module is policy-only: it does not publish assets or write database rows.
The authenticated backend must supply actor_id; never trust creator IDs from a
browser payload. Legal ownership is not inferred from this attribution record.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID


_ALLOWED_STUDIOS = frozenset({
    "image", "video", "music", "voice", "audio", "mini_cinema",
    "editor", "media_library", "prompt_studio", "3d", "2d", "social", "education",
})
_ALLOWED_ORIGINS = frozenset({"generated", "uploaded", "imported"})


def _uuid_text(value: str, field: str) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(f"invalid_{field}") from exc


def build_asset_provenance(
    actor_id: str,
    studio: str,
    origin: str,
    *,
    generation_job_id: str | None = None,
    source_asset_id: str | None = None,
    rights_confirmed: bool = False,
    likeness_consent: bool = False,
    voice_consent: bool = False,
    created_at: datetime | None = None,
) -> dict:
    """Build server-owned attribution metadata from the authenticated actor."""
    creator_id = _uuid_text(actor_id, "actor_id")
    module = (studio or "").strip().lower()
    source = (origin or "").strip().lower()
    if module not in _ALLOWED_STUDIOS:
        raise ValueError("unsupported_studio")
    if source not in _ALLOWED_ORIGINS:
        raise ValueError("unsupported_origin")
    for field, flag in (
        ("rights_confirmed", rights_confirmed),
        ("likeness_consent", likeness_consent),
        ("voice_consent", voice_consent),
    ):
        if type(flag) is not bool:
            raise ValueError(f"invalid_{field}")
    job_id = _uuid_text(generation_job_id, "generation_job_id") if generation_job_id else None
    parent_id = _uuid_text(source_asset_id, "source_asset_id") if source_asset_id else None
    if source == "generated" and job_id is None:
        raise ValueError("generation_job_required")
    if source != "generated" and job_id is not None:
        raise ValueError("generation_job_not_allowed")
    timestamp = created_at or datetime.now(timezone.utc)
    if timestamp.tzinfo is None:
        raise ValueError("created_at_must_be_timezone_aware")
    return {
        "creator_user_id": creator_id,
        "created_by_user_id": creator_id,
        "studio": module,
        "origin": source,
        "generation_job_id": job_id,
        "source_asset_id": parent_id,
        "rights_confirmed": rights_confirmed,
        "likeness_consent": likeness_consent,
        "voice_consent": voice_consent,
        "attribution_version": 1,
        "attributed_at": timestamp.astimezone(timezone.utc).isoformat(),
    }


@dataclass(frozen=True)
class PublicationDecision:
    allowed: bool
    reason: str


def evaluate_publication(
    actor_id: str,
    asset_owner_id: str,
    provenance: dict,
    *,
    moderation_status: str,
    includes_third_party_likeness: bool = False,
    includes_cloned_or_identifiable_voice: bool = False,
) -> PublicationDecision:
    """Check the minimum publication gates; unknown or malformed data denies."""
    try:
        actor = _uuid_text(actor_id, "actor_id")
        owner = _uuid_text(asset_owner_id, "asset_owner_id")
        creator = _uuid_text(provenance.get("creator_user_id"), "creator_user_id")
        created_by = _uuid_text(provenance.get("created_by_user_id"), "created_by_user_id")
    except (ValueError, AttributeError):
        return PublicationDecision(False, "invalid_attribution")
    if actor != owner or creator != owner or created_by != owner:
        return PublicationDecision(False, "not_asset_creator")
    if provenance.get("attribution_version") != 1:
        return PublicationDecision(False, "unsupported_attribution_version")
    if provenance.get("rights_confirmed") is not True:
        return PublicationDecision(False, "rights_confirmation_required")
    if includes_third_party_likeness and provenance.get("likeness_consent") is not True:
        return PublicationDecision(False, "likeness_consent_required")
    if includes_cloned_or_identifiable_voice and provenance.get("voice_consent") is not True:
        return PublicationDecision(False, "voice_consent_required")
    if moderation_status != "approved":
        return PublicationDecision(False, "moderation_approval_required")
    return PublicationDecision(True, "publication_allowed")
