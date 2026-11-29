"""Authenticated, quote-first Gemini TTS generation and private media storage."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from uuid import uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.schemas import GenerationJobCreateRequest
from app.services.generation_service import create_generation_job
from app.services.speech_provider import generate_gemini_speech


PRICING_VALID_UNTIL = "2026-12-31"
# Gemini Developer API Standard paid-tier rates through 2026-12-31.
# Audio output tokenization: 25 tokens/second. Estimates are ranges, not guarantees.
MODEL_RATES = {
    "gemini-3.8-flash-tts": {"input_per_million": 0.50, "audio_per_million": 9.00},
    "gemini-3.8-flash-lite-tts": {"input_per_million": 0.50, "audio_per_million": 6.00},
}
MAX_AUDIO_BYTES = 12 * 1024 * 1024


def _quote(settings: Settings, text: str, voice: str, style: str, language_code: str) -> dict:
    transcript = text.strip() if isinstance(text, str) else ""
    if not transcript or len(transcript) > 5000:
        raise HTTPException(status_code=422, detail="Текст должен содержать от 1 до 5000 символов.")
    model = settings.gemini_tts_model.strip()
    rates = MODEL_RATES.get(model)
    if not rates:
        raise HTTPException(status_code=503, detail="Для выбранной модели пока нет проверенного тарифа.")
    # This setting describes the tier selected in AI Studio; it does not change Google billing.
    tier = settings.gemini_api_tier.strip().lower()
    if tier not in {"free", "paid"}:
        tier = "unverified"
    words = max(1, len(transcript.split()))
    seconds_min = max(1, round(words / 3))
    seconds_max = max(seconds_min, round(words / 2))
    if tier == "free":
        usd_min = usd_max = 0.0
        pricing_tier = "Standard free tier"
        pricing_valid_until = None
        notice = ("Google lists this model as free on the Gemini API Standard Free Tier, subject to project rate limits. "
                  "Google may use Free Tier submitted data to improve its products. This app setting does not verify or "
                  "change the Google project billing tier; confirm the API key belongs to a Free Tier project.")
    elif tier == "paid":
        if date.today().isoformat() > PRICING_VALID_UNTIL:
            raise HTTPException(status_code=503, detail="Тариф Gemini устарел. Обновите цены в серверной конфигурации перед расчётом.")
        input_tokens = max(1, round(len(transcript) / 4))
        output_min, output_max = seconds_min * 25, seconds_max * 25
        usd_min = input_tokens * rates["input_per_million"] / 1_000_000 + output_min * rates["audio_per_million"] / 1_000_000
        usd_max = input_tokens * rates["input_per_million"] / 1_000_000 + output_max * rates["audio_per_million"] / 1_000_000
        pricing_tier = "Standard paid tier"
        pricing_valid_until = PRICING_VALID_UNTIL
        notice = "Approximate Gemini Developer API Standard Paid Tier estimate. Google determines the actual charge."
    else:
        usd_min = usd_max = None
        pricing_tier = "API tier not configured"
        pricing_valid_until = None
        notice = "Generation is disabled until the Google AI Studio project tier is checked and GEMINI_API_TIER is set to free or paid. This setting does not change Google billing."
    quote_basis = {"model": model, "text": transcript, "voice": voice, "style": style,
                   "language_code": language_code, "tier": tier, "valid_until": pricing_valid_until,
                   "usd_min": usd_min, "usd_max": usd_max}
    quote_id = sha256(json.dumps(quote_basis, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    tier_configured = tier in {"free", "paid"}
    return {
        "quote_id": quote_id, "provider": "Gemini Developer API", "model": model,
        "currency": "USD",
        "estimated_cost_min_usd": round(usd_min, 6) if usd_min is not None else None,
        "estimated_cost_max_usd": round(usd_max, 6) if usd_max is not None else None,
        "estimated_duration_min_seconds": seconds_min, "estimated_duration_max_seconds": seconds_max,
        "pricing_valid_until": pricing_valid_until, "pricing_tier": pricing_tier,
        "provider_configured": bool(settings.gemini_api_key),
        "storage_configured": bool(settings.supabase_url and settings.supabase_service_role_key),
        "provider_tier_configured": tier_configured,
        "can_generate": bool(settings.gemini_api_key and settings.supabase_url and settings.supabase_service_role_key and tier_configured),
        "notice": notice,
    }

def estimate_speech(settings: Settings, text: str, voice: str, style: str, language_code: str) -> dict:
    return _quote(settings, text, voice, style, language_code)


def _supabase_headers(settings: Settings, content_type: str = "application/json") -> dict[str, str]:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Личное облачное хранилище не настроено на сервере.")
    key = settings.supabase_service_role_key
    headers = {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": content_type}
    return headers


def _rest(settings: Settings, method: str, path: str, *, params=None, json_body=None, headers=None):
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/{path.lstrip('/')}"
    request_headers = _supabase_headers(settings)
    request_headers["Accept"] = "application/json"
    request_headers.update(headers or {})
    try:
        with httpx.Client(timeout=20.0) as client:
            response = client.request(method, url, params=params, json=json_body, headers=request_headers)
            response.raise_for_status()
            if response.status_code == 204 or not response.content:
                return None
            return response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Не удалось сохранить запись в медиатеке.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Облачное хранилище временно недоступно.") from exc


def generate_and_store_speech(
    settings: Settings, owner_id: str, *, text: str, voice: str, style: str,
    language_code: str, quote_id: str,
) -> dict:
    current_quote = _quote(settings, text, voice, style, language_code)
    if quote_id != current_quote["quote_id"]:
        raise HTTPException(status_code=409, detail="Расчёт изменился. Получите новую оценку перед подтверждением.")
    if not current_quote["can_generate"]:
        raise HTTPException(status_code=503, detail="На сервере не настроены Gemini API и личное хранилище Supabase.")
    _supabase_headers(settings)
    used_quote = _rest(
        settings, "GET", "generation_jobs",
        params={"owner_id": f"eq.{owner_id}", "settings->>quote_id": f"eq.{quote_id}",
                "select": "id", "limit": "1"},
    ) or []
    if used_quote:
        raise HTTPException(status_code=409, detail="Эта оценка уже использована. Рассчитайте новую перед повторной генерацией.")
    since = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    recent_jobs = _rest(
        settings, "GET", "generation_jobs",
        params={"owner_id": f"eq.{owner_id}", "kind": "eq.speech",
                "created_at": f"gte.{since}", "select": "id", "limit": "3"},
    ) or []
    if len(recent_jobs) >= 3:
        raise HTTPException(status_code=429, detail="Лимит озвучки: не более трёх запусков в час на аккаунт.")
    job = create_generation_job(settings, owner_id, GenerationJobCreateRequest(
        kind="speech", prompt=text.strip(),
        settings={"voice": voice, "style": style, "language_code": language_code, "quote_id": quote_id},
    ))
    job_id = job["id"]
    now = datetime.now(timezone.utc).isoformat()
    _rest(settings, "PATCH", "generation_jobs",
          params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
          json_body={"status": "processing", "provider": "gemini", "model": current_quote["model"],
                     "confirmed_at": now, "estimated_cost_usd": current_quote["estimated_cost_max_usd"],
                     "updated_at": now})
    object_path = f"{owner_id}/speech/{uuid4()}.wav"
    uploaded = False
    metadata_inserted = False
    try:
        audio = generate_gemini_speech(settings, text, voice=voice, style=style, language_code=language_code)
        if audio.mime_type != "audio/wav":
            raise HTTPException(status_code=502, detail="Провайдер вернул неподдерживаемый формат аудио.")
        if len(audio.content) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Полученный аудиофайл превышает допустимый размер.")
        storage_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{object_path}"
        headers = _supabase_headers(settings, "audio/wav")
        headers.update({"x-upsert": "false", "Cache-Control": "3600"})
        with httpx.Client(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
            response = client.post(storage_url, content=audio.content, headers=headers)
            response.raise_for_status()
        uploaded = True
        sign_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/studio-media/{object_path}"
        with httpx.Client(timeout=20.0) as client:
            signed = client.post(sign_url, json={"expiresIn": 3600}, headers=_supabase_headers(settings))
            signed.raise_for_status()
            signed_payload = signed.json()
        signed_path = signed_payload.get("signedURL") or signed_payload.get("signedUrl")
        if not isinstance(signed_path, str) or not signed_path:
            raise HTTPException(status_code=502, detail="Не удалось получить ссылку для прослушивания аудио.")
        audio_url = signed_path if signed_path.startswith("http") else settings.supabase_url.rstrip("/") + "/storage/v1" + signed_path
        asset_id = str(uuid4())
        created = _rest(settings, "POST", "media_assets", json_body={
            "id": asset_id, "owner_id": owner_id, "generation_job_id": job_id,
            "kind": "audio", "bucket_id": "studio-media", "object_path": object_path,
            "mime_type": audio.mime_type, "file_size_bytes": len(audio.content),
            "metadata": {"source": "gemini_tts", "model": audio.model, "voice": voice,
                         "language_code": language_code, "transcript": text.strip(),
                         "estimated_cost_min_usd": current_quote["estimated_cost_min_usd"],
                         "estimated_cost_max_usd": current_quote["estimated_cost_max_usd"]},
        }, headers={"Prefer": "return=representation"})
        if not created:
            raise HTTPException(status_code=502, detail="Не удалось зарегистрировать аудио в медиатеке.")
        metadata_inserted = True
        completed = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"status": "succeeded", "completed_at": completed, "updated_at": completed})
        return {"asset_id": asset_id, "job_id": job_id, "audio_url": audio_url,
                "mime_type": audio.mime_type, "file_size_bytes": len(audio.content),
                "provider": "gemini", "model": audio.model,
                "estimated_cost_min_usd": current_quote["estimated_cost_min_usd"],
                "estimated_cost_max_usd": current_quote["estimated_cost_max_usd"],
                "message": "Озвучка создана и сохранена в личной медиатеке. Ссылка действует один час."}
    except Exception as exc:
        if metadata_inserted:
            try:
                _rest(settings, "DELETE", "media_assets", params={"generation_job_id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"})
            except Exception:
                pass
        if uploaded:
            try:
                delete_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{object_path}"
                with httpx.Client(timeout=15.0) as client:
                    client.delete(delete_url, headers=_supabase_headers(settings))
            except Exception:
                pass
        try:
            completed = datetime.now(timezone.utc).isoformat()
            _rest(settings, "PATCH", "generation_jobs",
                  params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                  json_body={"status": "failed", "error_code": "speech_generation_failed",
                             "error_message": "Не удалось создать или сохранить аудиофайл.",
                             "completed_at": completed, "updated_at": completed})
        except Exception:
            pass
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, httpx.HTTPStatusError):
            raise HTTPException(status_code=502, detail="Не удалось получить или сохранить аудио.") from exc
        if isinstance(exc, httpx.HTTPError):
            raise HTTPException(status_code=503, detail="Сервис аудио временно недоступен.") from exc
        raise HTTPException(status_code=502, detail="Не удалось завершить создание озвучки.") from exc
