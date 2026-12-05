"""Quote-first Gemini image generation and private avatar/media storage."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import base64
import binascii
import json
from uuid import uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.schemas import GenerationJobCreateRequest
from app.services.generation_service import create_generation_job
from app.services.generation_quota import create_job_with_quota
from app.services.image_provider import ImageSubmissionUncertainError, generate_gemini_image
from app.services.provider_submission import mark_provider_submission_started


IMAGE_PRICES_USD = {"1K": 0.067, "2K": 0.101}
IMAGE_INPUT_PRICE_PER_MILLION_USD = 0.50
IMAGE_TEXT_OUTPUT_PRICE_PER_MILLION_USD = 3.00
IMAGE_OUTPUT_PRICE_PER_MILLION_USD = 60.00
IMAGE_OUTPUT_TOKENS = {"1K": 1120, "2K": 1680}
REFERENCE_IMAGE_MAX_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 18 * 1024 * 1024
REFERENCE_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}


def _actual_image_cost_usd(usage: object, image_size: str, model: str) -> float | None:
    """Calculate Standard Flash Image cost only from complete usage metadata."""
    if not isinstance(usage, dict) or model != "gemini-3.1-flash-image":
        return None
    try:
        prompt_tokens = int(usage["promptTokenCount"])
        candidate_tokens = int(usage["candidatesTokenCount"])
        thought_tokens = int(usage["thoughtsTokenCount"])
        tool_tokens = int(usage.get("toolUsePromptTokenCount", 0))
    except (KeyError, TypeError, ValueError):
        return None
    if min(prompt_tokens, candidate_tokens, thought_tokens, tool_tokens) < 0:
        return None

    details = usage.get("candidatesTokensDetails")
    if not isinstance(details, list):
        return None
    image_tokens = None
    for item in details:
        if not isinstance(item, dict):
            continue
        if str(item.get("modality", "")).upper() == "IMAGE":
            try:
                image_tokens = int(item["tokenCount"])
            except (KeyError, TypeError, ValueError):
                return None
            break
    expected_image_tokens = IMAGE_OUTPUT_TOKENS.get(image_size)
    if image_tokens is None or image_tokens != expected_image_tokens or candidate_tokens < image_tokens:
        return None

    text_output_tokens = candidate_tokens - image_tokens
    cost = (
        (prompt_tokens + tool_tokens) * IMAGE_INPUT_PRICE_PER_MILLION_USD
        + (text_output_tokens + thought_tokens) * IMAGE_TEXT_OUTPUT_PRICE_PER_MILLION_USD
        + image_tokens * IMAGE_OUTPUT_PRICE_PER_MILLION_USD
    ) / 1_000_000
    return round(cost, 6)


def _decode_reference_image(image_base64: str | None, mime_type: str | None) -> tuple[bytes | None, str | None, str | None]:
    if image_base64 is None and mime_type is None:
        return None, None, None
    if not image_base64 or mime_type not in REFERENCE_IMAGE_MIME_TYPES:
        raise HTTPException(status_code=422, detail="Эталонное изображение должно быть PNG, JPEG или WebP.")
    try:
        data = base64.b64decode(image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Не удалось прочитать эталонное изображение.") from exc
    if not data or len(data) > REFERENCE_IMAGE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Размер эталонного изображения не должен превышать 5 МБ.")
    digest = sha256(data).hexdigest()
    return data, mime_type, digest


def estimate_image(settings: Settings, prompt: str, aspect_ratio: str, image_size: str,
                   reference_image_base64: str | None = None, reference_image_mime: str | None = None) -> dict:
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= 3000:
        raise HTTPException(status_code=422, detail="Описание изображения должно содержать от 10 до 3000 символов.")
    if aspect_ratio not in {"1:1", "3:4", "4:3", "9:16", "16:9"} or image_size not in IMAGE_PRICES_USD:
        raise HTTPException(status_code=422, detail="Неподдерживаемый формат или размер изображения.")
    reference_bytes, reference_mime, reference_digest = _decode_reference_image(reference_image_base64, reference_image_mime)
    cost = round(IMAGE_PRICES_USD[image_size] + (0.00056 if reference_bytes else 0), 5)
    quote_basis = {"prompt": text, "aspect_ratio": aspect_ratio, "image_size": image_size,
                   "model": settings.gemini_image_model, "price_usd": cost, "reference_sha256": reference_digest,
                   "price_reviewed": "2026-12-05"}
    quote_id = sha256(json.dumps(quote_basis, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    ready = bool(settings.gemini_api_key and settings.supabase_url and settings.supabase_service_role_key
                 and settings.gemini_api_tier.strip().lower() == "paid")
    return {
        "quote_id": quote_id, "provider": "Google Gemini Nano Banana 2",
        "model": settings.gemini_image_model, "currency": "USD",
        "estimated_cost_usd": cost, "image_size": image_size, "aspect_ratio": aspect_ratio,
        "provider_configured": bool(settings.gemini_api_key),
        "storage_configured": bool(settings.supabase_url and settings.supabase_service_role_key),
        "provider_tier_verified": settings.gemini_api_tier.strip().lower() == "paid",
        "can_generate": ready,
        "reference_image_attached": bool(reference_bytes),
        "notice": "Ориентировочная цена по платному тарифу Gemini API на 05.12.2026. При эталонном изображении добавлена оценка входных image-токенов. Фактический счёт выставляет Google.",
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
        raise HTTPException(status_code=502, detail="Не удалось сохранить изображение в медиатеке.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Облачное хранилище временно недоступно.") from exc


def generate_and_store_image(settings: Settings, owner_id: str, *, prompt: str,
                             aspect_ratio: str, image_size: str, quote_id: str,
                             reference_image_base64: str | None = None,
                             reference_image_mime: str | None = None,
                             character_id: str | None = None) -> dict:
    reference_bytes, reference_mime, reference_digest = _decode_reference_image(reference_image_base64, reference_image_mime)
    quote = estimate_image(settings, prompt, aspect_ratio, image_size, reference_image_base64, reference_image_mime)
    if quote_id != quote["quote_id"]:
        raise HTTPException(status_code=409, detail="Оценка изменилась. Рассчитайте стоимость заново.")
    if not quote["can_generate"]:
        raise HTTPException(status_code=503, detail="На сервере не настроены Gemini API, платный API-уровень и личное хранилище.")
    _headers(settings)
    job = create_job_with_quota(
        settings, owner_id, "image", 5, 86400,
        lambda: create_generation_job(settings, owner_id, GenerationJobCreateRequest(
            kind="image", prompt=prompt.strip(),
            settings={"provider": "gemini_image", "model": quote["model"], "quote_id": quote_id,
                      "aspect_ratio": aspect_ratio, "image_size": image_size,
                      "reference_image_sha256": reference_digest, "reference_image_mime": reference_mime,
                      "character_id": character_id},
        )), _rest, quote_id=quote_id,
    )
    job_id = job["id"]
    now = datetime.now(timezone.utc).isoformat()
    _rest(settings, "PATCH", "generation_jobs",
          params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
          json_body={"status": "processing", "provider": "gemini", "model": quote["model"],
                     "confirmed_at": now, "estimated_cost_usd": quote["estimated_cost_usd"],
                     "updated_at": now})
    object_id = str(uuid4())
    uploaded = False
    metadata_inserted = False
    actual_cost = None
    try:
        mark_provider_submission_started(settings, owner_id, job, _rest, provider="gemini", model=quote["model"])
        image = generate_gemini_image(settings, prompt, aspect_ratio=aspect_ratio, image_size=image_size,
                                      reference_image=reference_bytes, reference_image_mime=reference_mime)
        actual_cost = _actual_image_cost_usd(image.usage, image_size, image.model)
        if actual_cost is not None:
            billed_at = datetime.now(timezone.utc).isoformat()
            try:
                _rest(settings, "PATCH", "generation_jobs",
                      params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                      json_body={"actual_cost_usd": actual_cost, "updated_at": billed_at})
            except Exception:
                # A billing-write outage must not throw away the generated image.
                # The success/failure terminal update retries actual_cost_usd.
                pass
        if image.mime_type not in {"image/png", "image/jpeg", "image/webp"} or not image.content or len(image.content) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=502, detail="Провайдер вернул пустое или слишком большое изображение.")
        extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[image.mime_type]
        object_path = f"{owner_id}/images/{object_id}.{extension}"
        upload_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{object_path}"
        headers = _headers(settings, image.mime_type)
        headers.update({"x-upsert": "false", "Cache-Control": "3600"})
        with httpx.Client(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
            response = client.post(upload_url, content=image.content, headers=headers)
            response.raise_for_status()
        uploaded = True
        sign_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/studio-media/{object_path}"
        with httpx.Client(timeout=20.0) as client:
            signed = client.post(sign_url, json={"expiresIn": 3600}, headers=_headers(settings))
            signed.raise_for_status()
            signed_data = signed.json()
        signed_path = signed_data.get("signedURL") or signed_data.get("signedUrl")
        if not isinstance(signed_path, str) or not signed_path:
            raise HTTPException(status_code=502, detail="Не удалось создать временную ссылку на изображение.")
        image_url = signed_path if signed_path.startswith("http") else settings.supabase_url.rstrip("/") + "/storage/v1" + signed_path
        asset_id = str(uuid4())
        created = _rest(settings, "POST", "media_assets", json_body={
            "id": asset_id, "owner_id": owner_id, "generation_job_id": job_id,
            "kind": "image", "bucket_id": "studio-media", "object_path": object_path,
            "mime_type": image.mime_type, "file_size_bytes": len(image.content),
            "metadata": {"source": "gemini_nano_banana", "model": image.model, "prompt": prompt.strip(),
                         "aspect_ratio": aspect_ratio, "image_size": image_size,
                         "estimated_cost_usd": quote["estimated_cost_usd"],
                         "actual_cost_usd": actual_cost,
                         "reference_image_sha256": reference_digest},
        }, headers={"Prefer": "return=representation"})
        if not created:
            raise HTTPException(status_code=502, detail="Не удалось добавить изображение в медиатеку.")
        metadata_inserted = True
        completed = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"status": "succeeded", "actual_cost_usd": actual_cost,
                         "completed_at": completed, "updated_at": completed})
        return {"asset_id": asset_id, "job_id": job_id, "image_url": image_url,
                "mime_type": image.mime_type, "file_size_bytes": len(image.content),
                "provider": "Google Gemini Nano Banana 2", "model": image.model,
                "estimated_cost_usd": quote["estimated_cost_usd"],
                "actual_cost_usd": actual_cost,
                "reference_image_used": bool(reference_bytes),
                "message": "Изображение создано и сохранено в личной медиатеке. Ссылка действует один час."}
    except Exception as exc:
        if isinstance(exc, ImageSubmissionUncertainError):
            # The provider may have accepted and billed the request. Preserve the
            # processing job and quota hold; never clean up or automatically retry.
            uncertain_at = datetime.now(timezone.utc).isoformat()
            try:
                _rest(settings, "PATCH", "generation_jobs",
                      params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                      json_body={
                          "status": "processing",
                          "settings": {**job.get("settings", {}),
                                       "submission_state": "unknown",
                                       "reconciliation_required": True},
                          "error_code": "image_submission_unknown",
                          "error_message": "Provider acceptance and actual cost require reconciliation.",
                          "updated_at": uncertain_at,
                      })
            except Exception:
                pass
            return {
                "job_id": job_id, "status": "processing",
                "reconciliation_required": True,
                "actual_cost_usd": None,
                "message": "Результат отправки изображения пока неизвестен. Не запускайте генерацию повторно; требуется сверка с провайдером.",
            }
        if metadata_inserted:
            try:
                _rest(settings, "DELETE", "media_assets", params={"generation_job_id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"})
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
                  json_body={"status": "failed", "error_code": "image_generation_failed",
                             "error_message": "Не удалось создать или сохранить изображение.",
                             "actual_cost_usd": actual_cost,
                             "completed_at": failed, "updated_at": failed})
        except Exception:
            pass
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, httpx.HTTPStatusError):
            raise HTTPException(status_code=502, detail="Не удалось загрузить или зарегистрировать изображение.") from exc
        raise HTTPException(status_code=502, detail="Не удалось завершить генерацию изображения.") from exc
