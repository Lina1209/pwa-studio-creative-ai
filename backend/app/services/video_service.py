"""Quote-first asynchronous Gemini Omni video generation and private storage."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import base64
import binascii
import json
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.schemas import GenerationJobCreateRequest
from app.services.generation_service import create_generation_job
from app.services.generation_quota import create_job_with_quota
from app.services.provider_submission import mark_provider_submission_started
from app.services.video_provider import (
    VideoProviderError, VideoSubmissionUncertainError, extract_gemini_video,
    get_gemini_video_operation, start_gemini_video,
)


VIDEO_INPUT_PRICE_PER_MILLION_USD = 1.50
VIDEO_TEXT_OUTPUT_PRICE_PER_MILLION_USD = 9.00
VIDEO_OUTPUT_PRICE_PER_MILLION_USD = 12.00
VIDEO_OUTPUT_TOKENS_PER_SECOND = 5792
VIDEO_PRICE_PER_SECOND_USD = VIDEO_OUTPUT_TOKENS_PER_SECOND * VIDEO_OUTPUT_PRICE_PER_MILLION_USD / 1_000_000
MAX_VIDEO_BYTES = 60 * 1024 * 1024
REFERENCE_IMAGE_MAX_BYTES = 5 * 1024 * 1024
REFERENCE_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}


def _actual_video_cost_usd(usage: object) -> float | None:
    """Calculate billable Omni 1.2 cost only from a complete provider usage record.

    Interactions usage separates input, tool-use input, output and thought tokens.
    Video output is priced separately from text/reasoning output.
    """
    if not isinstance(usage, dict):
        return None
    required = ("total_input_tokens", "total_tool_use_tokens",
                "total_output_tokens", "total_thought_tokens")
    values = {}
    for key in required:
        try:
            # Interactions marks tool-use tokens optional; omission means zero.
            raw_value = usage.get(key, 0) if key == "total_tool_use_tokens" else usage[key]
            values[key] = int(raw_value)
        except (KeyError, TypeError, ValueError):
            return None
        if values[key] < 0:
            return None

    output_modalities = usage.get("output_tokens_by_modality")
    if not isinstance(output_modalities, list):
        return None
    video_tokens = None
    for modality in output_modalities:
        if not isinstance(modality, dict):
            continue
        if str(modality.get("modality", "")).lower() == "video":
            try:
                video_tokens = int(modality["tokens"])
            except (KeyError, TypeError, ValueError):
                return None
            break
    if video_tokens is None or video_tokens < 0 or video_tokens > values["total_output_tokens"]:
        return None

    billable_input_tokens = values["total_input_tokens"] + values["total_tool_use_tokens"]
    billable_text_output_tokens = (
        values["total_output_tokens"] - video_tokens + values["total_thought_tokens"]
    )
    cost = (
        billable_input_tokens * VIDEO_INPUT_PRICE_PER_MILLION_USD
        + billable_text_output_tokens * VIDEO_TEXT_OUTPUT_PRICE_PER_MILLION_USD
        + video_tokens * VIDEO_OUTPUT_PRICE_PER_MILLION_USD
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
    return data, mime_type, sha256(data).hexdigest()


def estimate_video(settings: Settings, prompt: str, aspect_ratio: str, duration_seconds: int,
                   reference_image_base64: str | None = None, reference_image_mime: str | None = None) -> dict:
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= 3000:
        raise HTTPException(status_code=422, detail="Описание видео должно содержать от 10 до 3000 символов.")
    if aspect_ratio not in {"16:9", "9:16"} or duration_seconds not in {5, 8, 10}:
        raise HTTPException(status_code=422, detail="Неподдерживаемый формат или длительность видео.")
    reference_bytes, reference_mime, reference_digest = _decode_reference_image(reference_image_base64, reference_image_mime)
    estimated_prompt_tokens = max(1, round(len(text) / 4))
    input_cost = estimated_prompt_tokens * VIDEO_INPUT_PRICE_PER_MILLION_USD / 1_000_000
    if reference_bytes:
        input_cost += 1120 * VIDEO_INPUT_PRICE_PER_MILLION_USD / 1_000_000
    cost = round(VIDEO_PRICE_PER_SECOND_USD * duration_seconds + input_cost, 5)
    quote_basis = {"prompt": text, "aspect_ratio": aspect_ratio, "duration_seconds": duration_seconds,
                   "model": settings.gemini_video_model, "price_per_second": VIDEO_PRICE_PER_SECOND_USD,
                   "reference_sha256": reference_digest, "resolution": "720p", "price_reviewed": "2026-12-03"}
    quote_id = sha256(json.dumps(quote_basis, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    ready = bool(settings.gemini_api_key and settings.supabase_url and settings.supabase_service_role_key
                 and settings.gemini_api_tier.strip().lower() == "paid")
    return {
        "quote_id": quote_id, "provider": "Google Gemini Omni Flash",
        "model": settings.gemini_video_model, "currency": "USD",
        "estimated_cost_usd": cost, "duration_seconds": duration_seconds,
        "resolution": "720p", "aspect_ratio": aspect_ratio,
        "price_per_second_usd": VIDEO_PRICE_PER_SECOND_USD,
        "provider_configured": bool(settings.gemini_api_key),
        "storage_configured": bool(settings.supabase_url and settings.supabase_service_role_key),
        "provider_tier_verified": settings.gemini_api_tier.strip().lower() == "paid",
        "can_generate": ready,
        "reference_image_attached": bool(reference_bytes),
        "notice": "Оценка для видео 720p по тарифу Gemini Omni 1.2 Flash, действующему с 03.12.2026: около $0,0695 за секунду. Учтена оценка входных текстовых и image-токенов; reasoning-токены могут изменить итог. Окончательная сумма определяется данными usage и счётом Google.",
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
        raise HTTPException(status_code=502, detail="Не удалось обновить видеозадание в облаке.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Облачное хранилище временно недоступно.") from exc


def _signed_video_url(settings: Settings, object_path: str) -> str:
    sign_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/studio-media/{object_path}"
    with httpx.Client(timeout=20.0) as client:
        signed = client.post(sign_url, json={"expiresIn": 3600}, headers=_headers(settings))
        signed.raise_for_status()
        payload = signed.json()
    signed_path = payload.get("signedURL") or payload.get("signedUrl")
    if not isinstance(signed_path, str) or not signed_path:
        raise HTTPException(status_code=502, detail="Не удалось создать временную ссылку на видео.")
    return signed_path if signed_path.startswith("http") else settings.supabase_url.rstrip("/") + "/storage/v1" + signed_path


def create_video_generation(settings: Settings, owner_id: str, *, prompt: str,
                            aspect_ratio: str, duration_seconds: int, quote_id: str,
                            reference_image_base64: str | None = None,
                            reference_image_mime: str | None = None,
                            character_id: str | None = None) -> dict:
    reference_bytes, reference_mime, reference_digest = _decode_reference_image(reference_image_base64, reference_image_mime)
    quote = estimate_video(settings, prompt, aspect_ratio, duration_seconds, reference_image_base64, reference_image_mime)
    if quote_id != quote["quote_id"]:
        raise HTTPException(status_code=409, detail="Оценка изменилась. Рассчитайте стоимость заново.")
    if not quote["can_generate"]:
        raise HTTPException(status_code=503, detail="На сервере не настроены Gemini API, платный API-уровень и личное хранилище.")
    _headers(settings)
    job = create_job_with_quota(
        settings, owner_id, "video", 2, 86400,
        lambda: create_generation_job(settings, owner_id, GenerationJobCreateRequest(
            kind="video", prompt=prompt.strip(),
            settings={"provider": "gemini_omni", "model": quote["model"], "quote_id": quote_id,
                      "aspect_ratio": aspect_ratio, "duration_seconds": duration_seconds, "resolution": "720p",
                      "reference_image_sha256": reference_digest, "reference_image_mime": reference_mime,
                      "character_id": character_id},
        )), _rest, quote_id=quote_id,
    )
    job_id = job["id"]
    now = datetime.now(timezone.utc).isoformat()
    _rest(settings, "PATCH", "generation_jobs",
          params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
          json_body={"status": "processing", "provider": "google", "model": quote["model"],
                     "confirmed_at": now, "estimated_cost_usd": quote["estimated_cost_usd"],
                     "updated_at": now})
    operation = None
    try:
        mark_provider_submission_started(settings, owner_id, job, _rest, provider="google", model=quote["model"])
        operation = start_gemini_video(settings, prompt, aspect_ratio=aspect_ratio, duration_seconds=duration_seconds,
                                        reference_image=reference_bytes, reference_image_mime=reference_mime)
        # Once the provider returns an operation ID, never mark this job as an
        # ordinary failure: the paid request may already be running remotely.
        persisted_at = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"provider_job_id": operation.interaction_id,
                         "settings": {**job.get("settings", {}), "interaction_id": operation.interaction_id},
                         "updated_at": persisted_at})
        return {"job_id": job_id, "status": "processing", "model": quote["model"],
                "estimated_cost_usd": quote["estimated_cost_usd"], "poll_after_seconds": 10,
                "message": "Видеозадание запущено. Генерация обычно занимает больше минуты; статус можно обновлять на этой странице."}
    except Exception as exc:
        if isinstance(exc, VideoSubmissionUncertainError):
            # The request may have been accepted even though its response/ID was
            # lost. Keep the durable job non-terminal and never auto-resubmit.
            recovery_settings = {
                **job.get("settings", {}),
                "submission_state": "unknown",
                "reconciliation_required": True,
            }
            try:
                _rest(settings, "PATCH", "generation_jobs",
                      params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                      json_body={
                          "status": "processing",
                          "settings": recovery_settings,
                          "error_code": "video_provider_submission_unknown",
                          "error_message": "Исход отправки провайдеру неизвестен; требуется сверка. Повторный запуск запрещён.",
                          "updated_at": datetime.now(timezone.utc).isoformat(),
                      })
            except Exception as persistence_exc:
                raise HTTPException(
                    status_code=503,
                    detail="Провайдер мог принять видеозадание, но состояние не удалось сохранить. Не запускайте генерацию повторно; обратитесь к владельцу студии.",
                ) from persistence_exc
            return {
                "job_id": job_id,
                "status": "processing",
                "reconciliation_required": True,
                "message": "Ответ провайдера потерян или неполон. Задание сохранено для сверки; не запускайте эту генерацию повторно.",
            }
        if operation is not None and getattr(operation, "interaction_id", None):
            # Provider accepted the request. Retry persistence once and preserve
            # an explicit recoverable state instead of falsely marking it failed.
            interaction_id = operation.interaction_id
            recovery_settings = {
                **job.get("settings", {}),
                "interaction_id": interaction_id,
                "reconciliation_required": True,
            }
            recovery_update = {
                "status": "processing",
                "provider_job_id": interaction_id,
                "settings": recovery_settings,
                "error_code": "video_provider_accepted_persistence_retry",
                "error_message": "Провайдер принял задание; восстанавливаем связь со статусом.",
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            try:
                _rest(settings, "PATCH", "generation_jobs",
                      params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                      json_body=recovery_update)
                return {"job_id": job_id, "status": "processing", "recovery_pending": True,
                        "poll_after_seconds": 10,
                        "message": "Провайдер уже принял видеозадание. Сохранили идентификатор для восстановления; не запускайте повторную генерацию."}
            except Exception as persistence_exc:
                raise HTTPException(
                    status_code=503,
                    detail="Провайдер мог принять видеозадание, но связь со статусом пока не сохранена. Не запускайте генерацию повторно; обновите задание позже.",
                ) from persistence_exc
        try:
            failed = datetime.now(timezone.utc).isoformat()
            _rest(settings, "PATCH", "generation_jobs",
                  params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                  json_body={"status": "failed", "error_code": "video_start_failed",
                             "error_message": "Не удалось запустить видеогенерацию.",
                             "completed_at": failed, "updated_at": failed})
        except Exception:
            pass
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=502, detail="Не удалось запустить видеогенерацию Gemini.") from exc


def check_video_generation(settings: Settings, owner_id: str, job_id: UUID) -> dict:
    rows = _rest(settings, "GET", "generation_jobs", params={
        "id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}",
        "select": "id,status,prompt,settings,provider_job_id,estimated_cost_usd,actual_cost_usd,error_message",
        "limit": "1",
    }) or []
    if not rows:
        raise HTTPException(status_code=404, detail="Видеозадание не найдено.")
    job = rows[0]
    settings_data = job.get("settings") if isinstance(job.get("settings"), dict) else {}
    if job["status"] == "succeeded":
        object_path = settings_data.get("object_path")
        if not isinstance(object_path, str) or not object_path.startswith(owner_id + "/videos/"):
            raise HTTPException(status_code=502, detail="Не удалось найти готовый видеофайл.")
        return {"job_id": str(job_id), "status": "succeeded", "video_url": _signed_video_url(settings, object_path),
                "estimated_cost_usd": job.get("estimated_cost_usd"),
                "actual_cost_usd": job.get("actual_cost_usd"),
                "message": "Видео готово и сохранено в личной медиатеке. Ссылка действует один час."}
    if job["status"] == "failed":
        return {"job_id": str(job_id), "status": "failed", "message": job.get("error_message") or "Генерация не завершилась."}
    interaction_id = job.get("provider_job_id") or settings_data.get("interaction_id")
    if not interaction_id:
        if settings_data.get("reconciliation_required") or settings_data.get("submission_state") == "unknown":
            return {
                "job_id": str(job_id),
                "status": "processing",
                "reconciliation_required": True,
                "message": "Исход отправки провайдеру пока неизвестен. Не запускайте генерацию повторно; требуется сверка.",
            }
        raise HTTPException(status_code=409, detail="Провайдер ещё не вернул идентификатор видеозадания.")
    try:
        operation = get_gemini_video_operation(settings, interaction_id)
    except VideoProviderError as exc:
        raise HTTPException(status_code=503, detail="Не удалось проверить состояние генерации. Попробуйте обновить статус позже.") from exc
    status = operation.get("status")
    if status in {"in_progress", "queued", "running"}:
        return {"job_id": str(job_id), "status": "processing", "poll_after_seconds": 10,
                "message": "Видео ещё создаётся. Проверим снова через несколько секунд."}
    if status != "completed":
        failed = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"status": "failed", "error_code": "video_provider_failed",
                         "error_message": "Провайдер не смог создать видео.", "completed_at": failed, "updated_at": failed})
        return {"job_id": str(job_id), "status": "failed", "message": "Провайдер не смог создать видео. Неуспешный запрос не должен тарифицироваться."}
    object_path = None
    asset_id = None
    uploaded = False
    metadata_inserted = False
    actual_cost = None
    try:
        # Usage is available even if extracting/validating the returned media fails.
        usage = operation.get("usage") if isinstance(operation.get("usage"), dict) else {}
        actual_cost = _actual_video_cost_usd(usage)
        billed_at = datetime.now(timezone.utc).isoformat()
        if actual_cost is not None:
            try:
                _rest(settings, "PATCH", "generation_jobs",
                      params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                      json_body={"actual_cost_usd": actual_cost, "updated_at": billed_at})
            except Exception:
                # Keep the completed provider output; terminal success/failure
                # updates below retry the provider-confirmed actual cost.
                pass
        video = extract_gemini_video(operation)
        if video.mime_type != "video/mp4" or not video.content or len(video.content) > MAX_VIDEO_BYTES:
            raise HTTPException(status_code=502, detail="Провайдер вернул пустое или слишком большое видео.")
        object_path = f"{owner_id}/videos/{uuid4()}.mp4"
        upload_url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{object_path}"
        headers = _headers(settings, "video/mp4")
        headers.update({"x-upsert": "false", "Cache-Control": "3600"})
        with httpx.Client(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
            response = client.post(upload_url, content=video.content, headers=headers)
            response.raise_for_status()
        uploaded = True
        asset_id = str(uuid4())
        created = _rest(settings, "POST", "media_assets", json_body={
            "id": asset_id, "owner_id": owner_id, "generation_job_id": str(job_id),
            "kind": "video", "bucket_id": "studio-media", "object_path": object_path,
            "mime_type": video.mime_type, "file_size_bytes": len(video.content),
            "duration_seconds": settings_data.get("duration_seconds"),
            "metadata": {"source": "gemini_omni", "model": settings_data.get("model"),
                         "prompt": job.get("prompt"), "aspect_ratio": settings_data.get("aspect_ratio"),
                         "resolution": "720p", "estimated_cost_usd": job.get("estimated_cost_usd"),
                         "actual_cost_usd": actual_cost},
        }, headers={"Prefer": "return=representation"})
        if not created:
            raise HTTPException(status_code=502, detail="Не удалось зарегистрировать видео в медиатеке.")
        metadata_inserted = True
        completed = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"status": "succeeded", "actual_cost_usd": actual_cost,
                         "settings": {**settings_data, "object_path": object_path, "asset_id": asset_id},
                         "completed_at": completed, "updated_at": completed})
        return {"job_id": str(job_id), "status": "succeeded", "video_url": _signed_video_url(settings, object_path),
                "estimated_cost_usd": job.get("estimated_cost_usd"), "actual_cost_usd": actual_cost,
                "file_size_bytes": len(video.content),
                "message": "Видео готово и сохранено в личной медиатеке. Ссылка действует один час."}
    except Exception as exc:
        if metadata_inserted:
            try:
                _rest(settings, "DELETE", "media_assets", params={"generation_job_id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"})
            except Exception:
                pass
        if uploaded and object_path:
            try:
                with httpx.Client(timeout=15.0) as client:
                    client.delete(f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{object_path}", headers=_headers(settings))
            except Exception:
                pass
        try:
            failed = datetime.now(timezone.utc).isoformat()
            update = {"status": "failed", "error_code": "video_storage_failed",
                      "error_message": "Не удалось сохранить готовое видео в личной медиатеке.",
                      "completed_at": failed, "updated_at": failed}
            if actual_cost is not None:
                update["actual_cost_usd"] = actual_cost
            _rest(settings, "PATCH", "generation_jobs",
                  params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"}, json_body=update)
        except Exception:
            pass
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(status_code=502, detail="Не удалось получить или сохранить готовое видео.") from exc
