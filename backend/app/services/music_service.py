"""Quote-first Lyria music generation and private media storage."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from uuid import uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.schemas import GenerationJobCreateRequest
from app.services.generation_service import create_generation_job
from app.services.media_asset_adapter import canonical_media_asset_payload
from app.services.music_provider import generate_lyria_music


MODEL_PRICES_USD = {"lyria-3.5": 0.08, "lyria-3-clip-preview": 0.04}
MAX_AUDIO_BYTES = 40 * 1024 * 1024


def estimate_music(settings: Settings, prompt: str, model: str) -> dict:
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= 3000:
        raise HTTPException(status_code=422, detail="Описание музыки должно содержать от 10 до 3000 символов.")
    if model not in MODEL_PRICES_USD:
        raise HTTPException(status_code=422, detail="Выбрана неподдерживаемая музыкальная модель.")
    cost = MODEL_PRICES_USD[model]
    quote_basis = {"prompt": text, "model": model, "price_usd": cost, "price_reviewed": "2026-11-29"}
    quote_id = sha256(json.dumps(quote_basis, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    return {
        "quote_id": quote_id, "provider": "Google Lyria", "model": model,
        "currency": "USD", "estimated_cost_usd": cost,
        "duration_label": "30 секунд" if model == "lyria-3-clip-preview" else "примерно 2 минуты",
        "provider_configured": bool(settings.gemini_api_key),
        "storage_configured": bool(settings.supabase_url and settings.supabase_service_role_key),
        "provider_tier_verified": settings.gemini_api_tier.strip().lower() == "paid",
        "can_generate": bool(settings.gemini_api_key and settings.supabase_url and settings.supabase_service_role_key and settings.gemini_api_tier.strip().lower() == "paid"),
        "notice": "Цена за один успешный запрос по тарифу Gemini API на 29.11.2026. Полная композиция — около двух минут; короткий клип — 30 секунд. Фактическая доступность модели и итоговый счёт зависят от проекта Google.",
    }


def _headers(settings: Settings, content_type: str = "application/json") -> dict[str, str]:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Личное хранилище не настроено на сервере.")
    key = settings.supabase_service_role_key
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": content_type}


def _rest(settings: Settings, method: str, path: str, *, params=None, json_body=None, headers=None):
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/{path.lstrip('/')}"
    request_headers = _headers(settings)
    request_headers["Accept"] = "application/json"
    request_headers.update(headers or {})
    try:
        with httpx.Client(timeout=25.0) as client:
            response = client.request(method, url, params=params, json=json_body, headers=request_headers)
            response.raise_for_status()
            if response.status_code == 204 or not response.content:
                return None
            return response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Не удалось сохранить музыкальный файл в медиатеке.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Облачное хранилище временно недоступно.") from exc


def generate_and_store_music(settings: Settings, owner_id: str, *, prompt: str, model: str, quote_id: str) -> dict:
    quote = estimate_music(settings, prompt, model)
    if quote_id != quote["quote_id"]:
        raise HTTPException(status_code=409, detail="Оценка изменилась. Рассчитайте стоимость заново.")
    if not quote["can_generate"]:
        raise HTTPException(status_code=503, detail="На сервере не настроены Gemini API, платный API-уровень и личное хранилище.")
    _headers(settings)
    used_quote = _rest(
        settings, "GET", "generation_jobs",
        params={"owner_id": f"eq.{owner_id}", "settings->>quote_id": f"eq.{quote_id}",
                "select": "id", "limit": "1"},
    ) or []
    if used_quote:
        raise HTTPException(status_code=409, detail="Эта оценка уже использована. Рассчитайте новую перед повторной генерацией.")
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    recent = _rest(settings, "GET", "generation_jobs", params={
        "owner_id": f"eq.{owner_id}", "kind": "eq.music",
        "created_at": f"gte.{since}", "select": "id", "limit": "3",
    }) or []
    if len(recent) >= 3:
        raise HTTPException(status_code=429, detail="Лимит музыки: не более трёх генераций за 24 часа.")
    job = create_generation_job(settings, owner_id, GenerationJobCreateRequest(
        kind="music", prompt=prompt.strip(),
        settings={"provider": "lyria", "model": model, "quote_id": quote_id},
    ))
    job_id = job["id"]
    now = datetime.now(timezone.utc).isoformat()
    _rest(settings, "PATCH", "generation_jobs",
          params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
          json_body={"status": "processing", "provider": "google", "model": model,
                     "confirmed_at": now, "estimated_cost_usd": quote["estimated_cost_usd"],
                     "updated_at": now})
    object_path = f"{owner_id}/music/{uuid4()}.mp3"
    uploaded = False
    metadata_inserted = False
    try:
        music = generate_lyria_music(settings, prompt, model)
        billed_at = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"actual_cost_usd": quote["estimated_cost_usd"], "updated_at": billed_at})
        if music.mime_type != "audio/mpeg" or not music.content or len(music.content) > MAX_AUDIO_BYTES:
            raise HTTPException(status_code=502, detail="Провайдер вернул пустой или слишком большой аудиофайл.")
        upload_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{object_path}"
        headers = _headers(settings, "audio/mpeg")
        headers.update({"x-upsert": "false", "Cache-Control": "3600"})
        with httpx.Client(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
            response = client.post(upload_url, content=music.content, headers=headers)
            response.raise_for_status()
        uploaded = True
        sign_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/studio-media/{object_path}"
        with httpx.Client(timeout=20.0) as client:
            signed = client.post(sign_url, json={"expiresIn": 3600}, headers=_headers(settings))
            signed.raise_for_status()
            signed_data = signed.json()
        signed_path = signed_data.get("signedURL") or signed_data.get("signedUrl")
        if not isinstance(signed_path, str) or not signed_path:
            raise HTTPException(status_code=502, detail="Не удалось создать временную ссылку на композицию.")
        audio_url = signed_path if signed_path.startswith("http") else settings.supabase_url.rstrip("/") + "/storage/v1" + signed_path
        asset_id = str(uuid4())
        asset_payload = canonical_media_asset_payload(
            owner_id=owner_id, asset_id=asset_id, file_name=object_path.rsplit("/", 1)[-1],
            file_type=music.mime_type, storage_path=object_path,
            metadata={"generation_job_id": job_id, "kind": "audio", "bucket_id": "studio-media",
                      "file_size_bytes": len(music.content), "source": "google_lyria", "model": model,
                      "prompt": prompt.strip(), "lyrics": music.lyrics,
                      "estimated_cost_usd": quote["estimated_cost_usd"]},
        )
        created = _rest(settings, "POST", "media_assets", json_body=asset_payload,
                        headers={"Prefer": "return=representation"})
        if not created:
            raise HTTPException(status_code=502, detail="Не удалось добавить композицию в медиатеку.")
        metadata_inserted = True
        completed = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"status": "succeeded", "actual_cost_usd": quote["estimated_cost_usd"],
                         "completed_at": completed, "updated_at": completed})
        return {"asset_id": asset_id, "job_id": job_id, "audio_url": audio_url,
                "mime_type": music.mime_type, "file_size_bytes": len(music.content),
                "provider": "Google Lyria", "model": model, "lyrics": music.lyrics,
                "estimated_cost_usd": quote["estimated_cost_usd"],
                "message": "Композиция создана и сохранена в вашей личной медиатеке. Ссылка действует один час."}
    except Exception as exc:
        if metadata_inserted:
            try:
                _rest(settings, "DELETE", "media_assets", params={"id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}"})
            except Exception:
                pass
        if uploaded:
            try:
                with httpx.Client(timeout=15.0) as client:
                    client.delete(f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{object_path}", headers=_headers(settings))
            except Exception:
                pass
        try:
            failed = datetime.now(timezone.utc).isoformat()
            _rest(settings, "PATCH", "generation_jobs",
                  params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                  json_body={"status": "failed", "error_code": "music_generation_failed",
                             "error_message": "Не удалось создать или сохранить музыкальный файл.",
                             "completed_at": failed, "updated_at": failed})
        except Exception:
            pass
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, httpx.HTTPStatusError):
            raise HTTPException(status_code=502, detail="Не удалось получить или сохранить музыкальный файл.") from exc
        if isinstance(exc, httpx.HTTPError):
            raise HTTPException(status_code=503, detail="Музыкальный сервис временно недоступен.") from exc
        raise HTTPException(status_code=502, detail="Не удалось завершить создание музыки.") from exc
