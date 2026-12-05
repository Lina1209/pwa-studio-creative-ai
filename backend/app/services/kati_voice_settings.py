"""Owner-only persistence for Kati's default TTS voice profile."""
from __future__ import annotations

from datetime import datetime, timezone
import re
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings

SUPPORTED_KATI_VOICES = {
    "Achernar", "Achird", "Algenib", "Algieba", "Alnilam", "Aoede", "Autonoe",
    "Callirrhoe", "Charon", "Despina", "Enceladus", "Erinome", "Fenrir", "Gacrux",
    "Iapetus", "Kore", "Laomedeia", "Leda", "Orus", "Puck", "Pulcherrima",
    "Rasalgethi", "Sadachbia", "Sadaltager", "Schedar", "Sulafat", "Umbriel",
    "Vindemiatrix", "Zephyr", "Zubenelgenubi",
}


def _request(settings: Settings, method: str, owner_id: str, payload: dict | None = None):
    try:
        owner = str(UUID(owner_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="Invalid owner account.") from exc
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Kati voice settings storage is not configured.")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=representation",
    }
    try:
        response = httpx.request(
            method,
            f"{settings.supabase_url.rstrip('/')}/rest/v1/kati_voice_settings",
            headers=headers,
            params=({"owner_id": f"eq.{owner}", "select": "owner_id,voice_id,language_code,style,updated_at"} if method == "GET" else {"on_conflict": "owner_id", "select": "owner_id,voice_id,language_code,style,updated_at"}),
            json=payload,
            timeout=12.0,
        )
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Kati voice settings storage is temporarily unavailable.") from exc


def get_kati_voice_settings(settings: Settings, owner_id: str) -> dict:
    rows = _request(settings, "GET", owner_id)
    if rows:
        row = rows[0]
        return {key: row[key] for key in ("voice_id", "language_code", "style", "updated_at")}
    return {
        "voice_id": "Kore",
        "language_code": "ru-RU",
        "style": "warm, friendly, clear Russian female conversational voice",
        "updated_at": None,
    }


def save_kati_voice_settings(settings: Settings, owner_id: str, voice_id: str, language_code: str, style: str) -> dict:
    if voice_id not in SUPPORTED_KATI_VOICES:
        raise HTTPException(status_code=422, detail="Unsupported Kati voice.")
    if not isinstance(language_code, str) or not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", language_code):
        raise HTTPException(status_code=422, detail="Invalid language code.")
    if not isinstance(style, str) or not 1 <= len(style.strip()) <= 300:
        raise HTTPException(status_code=422, detail="Voice style must contain 1–300 characters.")
    now = datetime.now(timezone.utc).isoformat()
    try:
        owner = str(UUID(owner_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="Invalid owner account.") from exc
    rows = _request(settings, "POST", owner, {
        "owner_id": owner, "voice_id": voice_id, "language_code": language_code,
        "style": style.strip(), "updated_at": now,
    })
    if not rows:
        raise HTTPException(status_code=502, detail="Kati voice settings were not saved.")
    row = rows[0]
    return {key: row[key] for key in ("voice_id", "language_code", "style", "updated_at")}
