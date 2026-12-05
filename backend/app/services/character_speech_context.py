"""Resolve a reusable character's safe, provider-supported TTS settings."""
from __future__ import annotations

import re

from fastapi import HTTPException

from app.core.config import Settings
from app.services.character_context import resolve_character_context

SUPPORTED_TTS_VOICES = {
    "Achernar", "Achird", "Algenib", "Algieba", "Alnilam", "Aoede", "Autonoe",
    "Callirrhoe", "Charon", "Despina", "Enceladus", "Erinome", "Fenrir", "Gacrux",
    "Iapetus", "Kore", "Laomedeia", "Leda", "Orus", "Puck", "Pulcherrima",
    "Rasalgethi", "Sadachbia", "Sadaltager", "Schedar", "Sulafat", "Umbriel",
    "Vindemiatrix", "Zephyr", "Zubenelgenubi",
}
LANGUAGE_PATTERN = re.compile(r"^[a-z]{2,3}(?:-[A-Z]{2})?$")
MAX_STYLE_CHARS = 300


def resolve_character_speech_settings(
    settings: Settings,
    owner_id: str,
    character_id: str | None,
    *,
    fallback_voice: str,
    fallback_style: str,
    fallback_language_code: str,
) -> dict:
    """Apply a library voice profile, without fetching its image or exposing profile internals."""
    if not character_id:
        return {
            "character_id": None,
            "voice": fallback_voice,
            "style": fallback_style[:MAX_STYLE_CHARS],
            "language_code": fallback_language_code,
        }

    context = resolve_character_context(
        settings, owner_id, character_id, include_reference_image=False,
    )
    profile = context.get("voice_profile")
    if not isinstance(profile, dict):
        profile = {}

    voice = profile.get("voice") or profile.get("voice_id") or fallback_voice
    if voice not in SUPPORTED_TTS_VOICES:
        raise HTTPException(
            status_code=422,
            detail="В профиле персонажа указан неподдерживаемый голос. Выберите один из доступных голосов Gemini.",
        )

    language_code = profile.get("language_code") or fallback_language_code
    if not isinstance(language_code, str) or not LANGUAGE_PATTERN.fullmatch(language_code):
        raise HTTPException(status_code=422, detail="В профиле персонажа указан некорректный язык озвучки.")

    notes = profile.get("style") or profile.get("notes") or ""
    if not isinstance(notes, str):
        notes = ""
    notes = " ".join(notes.split())[:180]
    base_style = " ".join((fallback_style or "").split())
    effective_style = "; ".join(part for part in (base_style, notes) if part)[:MAX_STYLE_CHARS]

    return {
        "character_id": context["character_id"],
        "voice": voice,
        "style": effective_style,
        "language_code": language_code,
    }
