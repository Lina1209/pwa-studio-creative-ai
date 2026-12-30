from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_UP
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.credit_service import get_credit_balance
from app.services.media_upload_service import ensure_project_owned
from app.services.supabase_rest import service_role_headers
from app.services.token_budget_service import _is_configured_owner

MODEL_ID = "gemini-3.8-flash-lite-tts"
CREDIT_USD_UNIT = Decimal("0.01")
CREDIT_PRICE_VERSION = "usd-cent-v1"
USD_PER_MILLION = Decimal("1000000")
USD_QUANTUM = Decimal("0.000001")
RESERVATION_MARGIN = Decimal("1.25")


def _rate(value: str | None) -> Decimal | None:
    if value is None or not value.strip():
        return None
    try:
        parsed = Decimal(value.strip())
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() and parsed > 0 else None


def _configured_price(settings: Settings) -> tuple[Decimal, Decimal, str]:
    if not settings.gemini_tts_enabled or not settings.gemini_tts_paid_requests_enabled:
        raise HTTPException(status_code=503, detail="Генерация речи Gemini пока отключена владельцем.")
    if not settings.gemini_tts_service_account_json or not settings.gemini_tts_project_id:
        raise HTTPException(status_code=503, detail="Gemini Enterprise / Vertex AI credentials and project are not configured.")
    input_rate = _rate(settings.gemini_tts_input_rate_usd_per_million)
    audio_rate = _rate(settings.gemini_tts_audio_rate_usd_per_million)
    version = (settings.gemini_tts_price_version or "").strip()
    if input_rate is None or audio_rate is None or not version:
        raise HTTPException(status_code=503, detail="Для Gemini TTS не задан подтверждённый тариф. Запрос остановлен.")
    return input_rate, audio_rate, version


def _validate_request(text: str, voice: str, style: str | None) -> tuple[str, str, str | None]:
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 20000:
        raise HTTPException(status_code=422, detail="Текст должен содержать от 1 до 20 000 символов.")
    if not isinstance(voice, str) or not voice.strip() or len(voice.strip()) > 80:
        raise HTTPException(status_code=422, detail="Некорректное имя голоса.")
    if style is not None and (not isinstance(style, str) or len(style) > 1000):
        raise HTTPException(status_code=422, detail="Описание стиля не должно превышать 1 000 символов.")
    return text.strip(), voice.strip(), style.strip() if style and style.strip() else None


def _estimate(text: str, input_rate: Decimal, audio_rate: Decimal) -> tuple[Decimal, int, int]:
    # Conservative preflight: 1 text token per 2 characters and 1.5 spoken
    # words/second. The 25% margin is applied after both modality estimates.
    input_tokens = max(1, math.ceil(len(text) / 2))
    words = max(1, len(text.split()))
    duration_seconds = min(600, max(5, math.ceil(words / 1.5)))
    audio_tokens = duration_seconds * 25
    raw = (
        Decimal(input_tokens) * input_rate
        + Decimal(audio_tokens) * audio_rate
    ) / USD_PER_MILLION
    reserved = (raw * RESERVATION_MARGIN).quantize(USD_QUANTUM, rounding=ROUND_UP)
    if reserved <= 0:
        reserved = USD_QUANTUM
    return reserved, input_tokens, audio_tokens


def _fingerprint(text: str, voice: str, style: str | None, project_id: str | None,
                 cost: Decimal, credits: int, price_version: str) -> str:
    snapshot = {
        "text": text, "voice": voice, "style": style, "project_id": project_id,
        "model": MODEL_ID, "estimated_cost_usd": str(cost),
        "estimated_credits": credits, "price_version": price_version,
    }
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _rest(settings: Settings, method: str, path: str, *, params=None, body=None, prefer=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Хранилище PWA Studio не настроено.")
    headers = service_role_headers(settings.supabase_service_role_key, prefer=prefer)
    if body is not None:
        headers["Content-Type"] = "application/json"
    try:
        with httpx.Client(timeout=12.0) as client:
            response = client.request(
                method, f"{settings.supabase_url.rstrip('/')}/rest/v1/{path}",
                params=params, json=body, headers=headers,
            )
            response.raise_for_status()
            return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=503, detail="Не удалось подтвердить операцию Gemini TTS в хранилище.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Хранилище Gemini TTS временно недоступно.") from exc


def estimate_speech(
    settings: Settings, owner_id: str, *, text: str, voice: str = "Kore",
    style: str | None = None, project_id: str | None = None,
) -> dict:
    transcript, selected_voice, selected_style = _validate_request(text, voice, style)
    input_rate, audio_rate, price_version = _configured_price(settings)
    verified_project = ensure_project_owned(settings, owner_id, project_id)
    project = str(verified_project) if verified_project else None
    cost, input_tokens, audio_tokens = _estimate(transcript, input_rate, audio_rate)
    credits = max(1, int((cost / CREDIT_USD_UNIT).to_integral_value(rounding=ROUND_UP)))
    owner_exempt = _is_configured_owner(settings, owner_id)
    balance = {"available_credits": 0, "reserved_credits": 0} if owner_exempt else get_credit_balance(settings, owner_id)
    fingerprint = _fingerprint(transcript, selected_voice, selected_style, project, cost, credits, price_version)
    quote_id = str(uuid4())
    _rest(settings, "POST", "speech_generation_quotes", body={
        "quote_id": quote_id, "owner_id": owner_id, "request_fingerprint": fingerprint,
        "model": MODEL_ID, "voice": selected_voice, "style": selected_style,
        "project_id": project, "estimated_cost_usd": str(cost),
        "estimated_credits": credits, "price_version": price_version,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    })
    return {
        "quote_id": quote_id, "provider": "Google Gemini", "model": MODEL_ID,
        "voice": selected_voice, "currency": "USD",
        "estimated_cost_usd": str(cost), "estimated_credits": credits,
        "price_version": price_version, "owner_credit_exempt": owner_exempt,
        "available_credits": balance["available_credits"],
        "credits_sufficient": owner_exempt or balance["available_credits"] >= credits,
        "estimated_input_tokens": input_tokens, "estimated_audio_tokens": audio_tokens,
        "provider_configured": bool(settings.gemini_tts_service_account_json and settings.gemini_tts_project_id),
        "can_generate": bool(owner_exempt or balance["available_credits"] >= credits),
        "expires_in_seconds": 300,
    }


def admit_speech(
    settings: Settings, owner_id: str, *, quote_id: str, text: str, voice: str = "Kore",
    style: str | None = None, project_id: str | None = None,
) -> dict:
    transcript, selected_voice, selected_style = _validate_request(text, voice, style)
    input_rate, audio_rate, price_version = _configured_price(settings)
    try:
        quote_uuid = str(UUID(quote_id))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Некорректный quote_id.") from exc
    verified_project = ensure_project_owned(settings, owner_id, project_id)
    project = str(verified_project) if verified_project else None
    cost, _, _ = _estimate(transcript, input_rate, audio_rate)
    credits = max(1, int((cost / CREDIT_USD_UNIT).to_integral_value(rounding=ROUND_UP)))
    fingerprint = _fingerprint(transcript, selected_voice, selected_style, project, cost, credits, price_version)
    owner_exempt = _is_configured_owner(settings, owner_id)
    rows = _rest(settings, "POST", "rpc/admit_speech_generation_job", body={
        "p_owner_id": owner_id, "p_quote_id": quote_uuid,
        "p_request_fingerprint": fingerprint, "p_prompt": transcript,
        "p_voice": selected_voice, "p_style": selected_style,
        "p_project_id": project, "p_owner_credit_exempt": owner_exempt,
    })
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise HTTPException(status_code=503, detail="Финансовое резервирование Gemini TTS не подтверждено.")
    result = rows[0]
    if result.get("outcome") != "admitted":
        raise HTTPException(status_code=409, detail="Эта оценка уже использована. Повторная генерация заблокирована.")
    return {
        "job_id": result.get("job_id"),
        "financial_link_id": result.get("financial_link_id"),
        "quote_id": quote_uuid,
        "owner_credit_exempt": owner_exempt,
        "estimated_cost_usd": str(cost),
        "estimated_credits": 0 if owner_exempt else credits,
        "price_version": price_version,
        "model": MODEL_ID,
        "status": "admitted",
    }
