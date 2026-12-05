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
from app.services.generation_quota import create_job_with_quota
from app.services.speech_provider import SpeechSubmissionUncertainError, generate_gemini_speech
from app.services.provider_submission import mark_provider_submission_started
from app.services.audio_cleanup import cleanup_audio_artifacts


# Gemini Developer API Standard paid-tier pricing schedule.
# Google publishes the promotional rates through 2026-12-31 and the next rates
# effective 2027-01-01. Audio output tokenization: 25 tokens/second.
# Estimates are ranges, not guarantees; the final invoice remains authoritative.
MODEL_RATE_SCHEDULE = {
    "gemini-3.8-flash-tts": (
        {"valid_from": "2026-01-01", "valid_until": "2026-12-31",
         "input_per_million": 0.50, "audio_per_million": 9.00},
        {"valid_from": "2027-01-01", "valid_until": None,
         "input_per_million": 1.00, "audio_per_million": 18.00},
    ),
    "gemini-3.8-flash-lite-tts": (
        {"valid_from": "2026-01-01", "valid_until": "2026-12-31",
         "input_per_million": 0.50, "audio_per_million": 6.00},
        {"valid_from": "2027-01-01", "valid_until": None,
         "input_per_million": 1.00, "audio_per_million": 12.00},
    ),
}
MAX_AUDIO_BYTES = 12 * 1024 * 1024


def _rates_for_date(model: str, pricing_date: date) -> dict | None:
    for schedule in MODEL_RATE_SCHEDULE.get(model, ()):
        start = date.fromisoformat(schedule["valid_from"])
        end = date.fromisoformat(schedule["valid_until"]) if schedule["valid_until"] else None
        if pricing_date >= start and (end is None or pricing_date <= end):
            return dict(schedule)
    return None


def _actual_speech_cost_usd(
    usage: object, model: str, input_rate: float, audio_rate: float,
) -> float | None:
    """Compute Standard TTS cost only from complete, modality-specific usage."""
    if not isinstance(usage, dict) or model not in MODEL_RATE_SCHEDULE:
        return None
    required = ("total_input_tokens", "total_tool_use_tokens",
                "total_output_tokens", "total_thought_tokens")
    values = {}
    for key in required:
        try:
            # The Interactions schema marks tool-use tokens optional; omitted means zero.
            raw_value = usage.get(key, 0) if key == "total_tool_use_tokens" else usage[key]
            values[key] = int(raw_value)
        except (KeyError, TypeError, ValueError):
            return None
        if values[key] < 0:
            return None

    output_modalities = usage.get("output_tokens_by_modality")
    if not isinstance(output_modalities, list):
        return None
    audio_tokens = None
    for modality in output_modalities:
        if not isinstance(modality, dict):
            continue
        if str(modality.get("modality", "")).lower() == "audio":
            try:
                audio_tokens = int(modality["tokens"])
            except (KeyError, TypeError, ValueError):
                return None
            break
    # This TTS quote models text input + audio output. If the provider reports
    # thought or other non-audio output tokens, leave actual cost unset rather
    # than guessing how those tokens map to the TTS SKU.
    if (audio_tokens is None or audio_tokens < 0
            or values["total_thought_tokens"] != 0
            or values["total_output_tokens"] != audio_tokens):
        return None

    billable_input_tokens = values["total_input_tokens"] + values["total_tool_use_tokens"]
    cost = (
        billable_input_tokens * input_rate + audio_tokens * audio_rate
    ) / 1_000_000
    return round(cost, 6)


def _quote(settings: Settings, text: str, voice: str, style: str, language_code: str, *, pricing_date: date | None = None) -> dict:
    transcript = text.strip() if isinstance(text, str) else ""
    if not transcript or len(transcript) > 5000:
        raise HTTPException(status_code=422, detail="Текст должен содержать от 1 до 5000 символов.")
    model = settings.gemini_tts_model.strip()
    effective_date = pricing_date or datetime.now(timezone.utc).date()
    rates = _rates_for_date(model, effective_date)
    if not rates:
        raise HTTPException(status_code=503, detail="Для выбранной модели на текущую дату нет проверенного тарифа.")
    words = max(1, len(transcript.split()))
    # Natural narration range: 2–3 words/sec. Text token count is approximate.
    seconds_min = max(1, round(words / 3))
    seconds_max = max(seconds_min, round(words / 2))
    input_tokens = max(1, round(len(transcript) / 4))
    output_min = seconds_min * 25
    output_max = seconds_max * 25
    usd_min = input_tokens * rates["input_per_million"] / 1_000_000 + output_min * rates["audio_per_million"] / 1_000_000
    usd_max = input_tokens * rates["input_per_million"] / 1_000_000 + output_max * rates["audio_per_million"] / 1_000_000
    quote_basis = {
        "model": model, "text": transcript, "voice": voice,
        "style": style, "language_code": language_code,
        "valid_from": rates["valid_from"], "valid_until": rates["valid_until"],
        "input_per_million": rates["input_per_million"], "audio_per_million": rates["audio_per_million"],
        "usd_min": round(usd_min, 8), "usd_max": round(usd_max, 8),
    }
    quote_id = sha256(json.dumps(quote_basis, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {
        "quote_id": quote_id, "provider": "Gemini Developer API", "model": model,
        "currency": "USD", "estimated_cost_min_usd": round(usd_min, 6),
        "estimated_cost_max_usd": round(usd_max, 6),
        "estimated_duration_min_seconds": seconds_min,
        "estimated_duration_max_seconds": seconds_max,
        "pricing_valid_from": rates["valid_from"],
        "pricing_valid_until": rates["valid_until"],
        "pricing_input_per_million_usd": rates["input_per_million"],
        "pricing_audio_per_million_usd": rates["audio_per_million"],
        "pricing_tier": "Standard paid tier",
        "provider_configured": bool(settings.gemini_api_key),
        "storage_configured": bool(settings.supabase_url and settings.supabase_service_role_key),
        "provider_tier_verified": settings.gemini_api_tier.strip().lower() == "paid",
        "can_generate": bool(settings.gemini_api_key and settings.supabase_url and settings.supabase_service_role_key and settings.gemini_api_tier.strip().lower() == "paid"),
        "notice": "Оценка приблизительная и рассчитана для платного Standard API. Фактический счёт выставляет Google. Бесплатный уровень не учитывается; Google указывает, что данные бесплатного уровня могут использоваться для улучшения продуктов, а данные платного уровня — нет. Убедитесь, что проект действительно переведён на платный API-уровень.",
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
    language_code: str, quote_id: str, character_id: str | None = None,
) -> dict:
    current_quote = _quote(settings, text, voice, style, language_code)
    if quote_id != current_quote["quote_id"]:
        raise HTTPException(status_code=409, detail="Расчёт изменился. Получите новую оценку перед подтверждением.")
    if not current_quote["can_generate"]:
        raise HTTPException(status_code=503, detail="На сервере не настроены Gemini API и личное хранилище Supabase.")
    _supabase_headers(settings)
    job = create_job_with_quota(
        settings, owner_id, "speech", 3, 3600,
        lambda: create_generation_job(settings, owner_id, GenerationJobCreateRequest(
            kind="speech", prompt=text.strip(),
            settings={"voice": voice, "style": style, "language_code": language_code,
                      "quote_id": quote_id, "character_id": character_id},
        )), _rest, quote_id=quote_id,
    )
    job_id = job["id"]
    object_path = f"{owner_id}/speech/{uuid4()}.wav"
    uploaded = False
    metadata_attempted = False
    actual_cost = None
    try:
        now = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"status": "processing", "provider": "gemini", "model": current_quote["model"],
                         "confirmed_at": now, "estimated_cost_usd": current_quote["estimated_cost_max_usd"],
                         "updated_at": now})
        mark_provider_submission_started(settings, owner_id, job, _rest, provider="gemini", model=current_quote["model"])
        audio = generate_gemini_speech(settings, text, voice=voice, style=style, language_code=language_code)
        actual_cost = _actual_speech_cost_usd(
            audio.usage, audio.model,
            current_quote["pricing_input_per_million_usd"],
            current_quote["pricing_audio_per_million_usd"],
        )
        if actual_cost is not None:
            billed_at = datetime.now(timezone.utc).isoformat()
            try:
                _rest(settings, "PATCH", "generation_jobs",
                      params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                      json_body={"actual_cost_usd": actual_cost, "updated_at": billed_at})
            except Exception:
                # Billing telemetry must not discard successfully generated audio.
                # The terminal job update below retries the same value.
                pass
        if (audio.mime_type != "audio/wav" or len(audio.content) < 44
                or audio.content[:4] != b"RIFF" or audio.content[8:12] != b"WAVE"):
            raise HTTPException(status_code=502, detail="Провайдер вернул некорректный WAV-файл.")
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
        metadata_attempted = True
        created = _rest(settings, "POST", "media_assets", json_body={
            "id": asset_id, "owner_id": owner_id, "generation_job_id": job_id,
            "kind": "audio", "bucket_id": "studio-media", "object_path": object_path,
            "mime_type": audio.mime_type, "file_size_bytes": len(audio.content),
            "metadata": {"source": "gemini_tts", "model": audio.model, "voice": voice,
                         "language_code": language_code, "transcript": text.strip(),
                         "estimated_cost_min_usd": current_quote["estimated_cost_min_usd"],
                         "estimated_cost_max_usd": current_quote["estimated_cost_max_usd"],
                         "actual_cost_usd": actual_cost},
        }, headers={"Prefer": "return=representation"})
        if not created:
            raise HTTPException(status_code=502, detail="Не удалось зарегистрировать аудио в медиатеке.")
        completed = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"status": "succeeded", "actual_cost_usd": actual_cost,
                         "completed_at": completed, "updated_at": completed})
        return {"asset_id": asset_id, "job_id": job_id, "audio_url": audio_url,
                "mime_type": audio.mime_type, "file_size_bytes": len(audio.content),
                "provider": "gemini", "model": audio.model,
                "estimated_cost_min_usd": current_quote["estimated_cost_min_usd"],
                "estimated_cost_max_usd": current_quote["estimated_cost_max_usd"],
                "actual_cost_usd": actual_cost,
                "message": "Озвучка создана и сохранена в личной медиатеке. Ссылка действует один час."}
    except Exception as exc:
        if isinstance(exc, SpeechSubmissionUncertainError):
            # The provider may have accepted and billed the request. Keep the
            # job and quota hold for manual reconciliation; do not auto-retry.
            uncertain_at = datetime.now(timezone.utc).isoformat()
            try:
                _rest(settings, "PATCH", "generation_jobs",
                      params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                      json_body={
                          "status": "processing",
                          "settings": {**job.get("settings", {}),
                                       "submission_state": "unknown",
                                       "reconciliation_required": True},
                          "error_code": "speech_submission_unknown",
                          "error_message": "Provider acceptance and actual cost require reconciliation.",
                          "updated_at": uncertain_at,
                      })
            except Exception:
                pass
            return {
                "job_id": job_id, "status": "processing",
                "reconciliation_required": True,
                "actual_cost_usd": None,
                "message": "Результат отправки озвучки пока неизвестен. Не запускайте запрос повторно; требуется сверка с провайдером.",
            }
        cleanup_audio_artifacts(
            settings,
            owner_id=owner_id,
            job=job,
            job_id=job_id,
            job_kind="speech",
            object_path=object_path,
            asset_id=asset_id if "asset_id" in locals() else None,
            metadata_attempted=metadata_attempted,
            uploaded=uploaded,
            rest_call=_rest,
            storage_client_factory=httpx.Client,
            headers_factory=_supabase_headers,
        )
        if actual_cost is not None:
            try:
                _rest(settings, "PATCH", "generation_jobs",
                      params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                      json_body={"actual_cost_usd": actual_cost,
                                 "updated_at": datetime.now(timezone.utc).isoformat()})
            except Exception:
                pass
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, httpx.HTTPStatusError):
            raise HTTPException(status_code=502, detail="Не удалось получить или сохранить аудио.") from exc
        if isinstance(exc, httpx.HTTPError):
            raise HTTPException(status_code=503, detail="Сервис аудио временно недоступен.") from exc
        raise HTTPException(status_code=502, detail="Не удалось завершить создание озвучки.") from exc
