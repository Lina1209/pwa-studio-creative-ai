"""Shared export entitlements for media produced by PWA Studio.

This policy decides access only. It does not create downloads, charge credits, or
claim that a provider can emit a format it does not support.
"""
from __future__ import annotations

from dataclasses import dataclass


STANDARD_EXPORTS = {
    "audio": frozenset({"mp3"}),
    "video": frozenset({"mp4"}),
}
SUBSCRIPTION_EXPORTS = {
    "audio": frozenset({"wav", "flac", "stems"}),
    "video": frozenset({"mp4_pro", "high_bitrate_mp4"}),
}


@dataclass(frozen=True)
class ExportDecision:
    allowed: bool
    requires_subscription: bool
    additional_export_credits: int
    generation_credits_are_separate: bool
    reason: str


def evaluate_export(
    media_kind: str,
    output_format: str,
    *,
    has_active_subscription: bool,
    provider_supports_format: bool,
) -> ExportDecision:
    kind = (media_kind or "").strip().lower()
    fmt = (output_format or "").strip().lower()
    if kind not in STANDARD_EXPORTS:
        return ExportDecision(False, False, 0, True, "unsupported_media_kind")
    if fmt in STANDARD_EXPORTS[kind]:
        if not provider_supports_format:
            return ExportDecision(False, False, 0, True, "provider_format_unavailable")
        return ExportDecision(True, False, 0, True, "standard_export_included")
    if fmt in SUBSCRIPTION_EXPORTS[kind]:
        if not has_active_subscription:
            return ExportDecision(False, True, 0, True, "subscription_required")
        if not provider_supports_format:
            return ExportDecision(False, True, 0, True, "provider_format_unavailable")
        return ExportDecision(True, True, 0, True, "premium_export_allowed")
    return ExportDecision(False, False, 0, True, "unsupported_export_format")
