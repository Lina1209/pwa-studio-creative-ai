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
from app.services.image_provider import generate_gemini_image


IMAGE_PRICES_USD = {"1K": 0.067, "2K": 0.101}
REFERENCE_IMAGE_MAX_BYTES = 5 * 1024 * 1024
MAX_IMAGE_BYTES = 18 * 1024 * 1024
REFERENCE_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}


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
                   reference_image_base64: str | None = None, reference_image_mime: str | None = None,
                   quote_nonce: str | None = None) -> dict:
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= 3000:
        raise HTTPException(status_code=422, detail="Описание изображения должно содержать от 10 до 3000 символов.")
    if aspect_ratio not in {"1:1", "3:4", "4:3", "9:16", "16:9"} or image_size not in IMAGE_PRICES_USD:
        raise HTTPException(status_code=422, detail="Неподдерживаемый формат или размер изображения.")
    reference_bytes, reference_mime, reference_digest = _decode_reference_image(reference_image_base64, reference_image_mime)
    cost = round(IMAGE_PRICES_USD[image_size] + (0.00056 if reference_bytes else 0), 5)
    nonce = quote_nonce or str(uuid4())
    quote_basis = {"prompt": text, "aspect_ratio": aspect_ratio, "image_size": image_size,
                   "model": settings.gemini_image_model, "price_usd": cost, "reference_sha256": reference_digest,
                   "price_reviewed": "2026-11-29", "quote_nonce": nonce}
    quote_id = sha256(json.dumps(quote_basis, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    ready = bool(settings.gemini_api_key and settings.supabase_url and settings.supabase_service_role_key
                 and settings.gemini_api_tier.strip().lower() == "paid")
    return {
        "quote_id": quote_id, "quote_nonce": nonce, "provider": "Google Gemini Nano Banana 2",
        "model": settings.gemini_image_model, "currency": "USD",
        "estimated_cost_usd": cost, "image_size": image_size, "aspect_ratio": aspect_ratio,
        "provider_configured": bool(settings.gemini_api_key),
        "storage_configured": bool(settings.supabase_url and settings.supabase_service_role_key),
        "provider_tier_verified": settings.gemini_api_tier.strip().lower() == "paid",
        "can_generate": ready,
        "reference_image_attached": bool(reference_bytes),
        "notice": "Ориентировочная цена по платному тарифу Gemini API на 29.11.2026. При эталонном изображении добавлена оценка входных image-токенов. Фактический счёт выставляет Google.",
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
                             aspect_ratio: str, image_size: str, quote_id: str, quote_nonce: str,
                             reference_image_base64: str | None = None,
                             reference_image_mime: str | None = None,
                             version_group_id: str | None = None) -> dict:
    reference_bytes, reference_mime, reference_digest = _decode_reference_image(reference_image_base64, reference_image_mime)
    quote = estimate_image(settings, prompt, aspect_ratio, image_size, reference_image_base64, reference_image_mime,
                            quote_nonce=quote_nonce)
    if quote_id != quote["quote_id"]:
        raise HTTPException(status_code=409, detail="Оценка изменилась. Рассчитайте стоимость заново.")
    if not quote["can_generate"]:
        raise HTTPException(status_code=503, detail="На сервере не настроены Gemini API, платный API-уровень и личное хранилище.")
    if version_group_id:
        owned_group = _rest(settings, "GET", "media_asset_version_groups", params={
            "id": f"eq.{version_group_id}", "owner_id": f"eq.{owner_id}", "select": "id", "limit": "1",
        }) or []
        if not owned_group:
            raise HTTPException(status_code=404, detail="История изображения не найдена в вашем аккаунте.")
    _headers(settings)
    used_quote = _rest(settings, "GET", "generation_jobs",
        params={"owner_id": f"eq.{owner_id}", "settings->>quote_id": f"eq.{quote_id}",
                "select": "id", "limit": "1"}) or []
    if used_quote:
        raise HTTPException(status_code=409, detail="Эта оценка уже использована. Рассчитайте новую перед генерацией.")
    # Reserve a quota slot atomically in Postgres before any paid provider call.
    # The database function serializes concurrent requests for this owner.
    reserved = _rest(settings, "POST", "rpc/reserve_image_generation_slot",
                     json_body={"p_owner_id": owner_id})
    if reserved is not True:
        raise HTTPException(status_code=429, detail="Лимит изображений: не более пяти попыток генерации за 24 часа.")
    job = create_generation_job(settings, owner_id, GenerationJobCreateRequest(
        kind="image", prompt=prompt.strip(),
        settings={"provider": "gemini_image", "model": quote["model"], "quote_id": quote_id,
                  "aspect_ratio": aspect_ratio, "image_size": image_size,
                  "reference_image_sha256": reference_digest, "reference_image_mime": reference_mime},
    ))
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
    try:
        image = generate_gemini_image(settings, prompt, aspect_ratio=aspect_ratio, image_size=image_size,
                                      reference_image=reference_bytes, reference_image_mime=reference_mime)
        if image.mime_type not in {"image/png", "image/jpeg", "image/webp"} or not image.content or len(image.content) > MAX_IMAGE_BYTES:
            raise HTTPException(status_code=502, detail="Провайдер вернул пустое или слишком большое изображение.")
        extension = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[image.mime_type]
        object_path = f"{owner_id}/images/{object_id}.{extension}"
        billed_at = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"actual_cost_usd": quote["estimated_cost_usd"], "updated_at": billed_at})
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
                         "reference_image_sha256": reference_digest},
        }, headers={"Prefer": "return=representation"})
        if not created:
            raise HTTPException(status_code=502, detail="Не удалось добавить изображение в медиатеку.")
        metadata_inserted = True
        history_version = None
        if version_group_id:
            try:
                history_version = add_image_version(
                    settings, owner_id, version_group_id, asset_id, "Новая генерация"
                )
            except Exception:
                # A history-link failure must not discard a successfully paid and saved image.
                history_version = {"attached": False}
        completed = datetime.now(timezone.utc).isoformat()
        _rest(settings, "PATCH", "generation_jobs",
              params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
              json_body={"status": "succeeded", "actual_cost_usd": quote["estimated_cost_usd"],
                         "completed_at": completed, "updated_at": completed})
        return {"asset_id": asset_id, "job_id": job_id, "image_url": image_url,
                "mime_type": image.mime_type, "file_size_bytes": len(image.content),
                "provider": "Google Gemini Nano Banana 2", "model": image.model,
                "estimated_cost_usd": quote["estimated_cost_usd"],
                "reference_image_used": bool(reference_bytes),
                "history_version": history_version,
                "message": "Изображение создано и сохранено в личной медиатеке. Ссылка действует один час."}
    except Exception as exc:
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
                             "completed_at": failed, "updated_at": failed})
        except Exception:
            pass
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, httpx.HTTPStatusError):
            raise HTTPException(status_code=502, detail="Не удалось загрузить или зарегистрировать изображение.") from exc
        raise HTTPException(status_code=502, detail="Не удалось завершить генерацию изображения.") from exc


def get_owned_image_reference(settings: Settings, owner_id: str, asset_id: str) -> tuple[bytes, str]:
    """Stream one private image through the authenticated API, avoiding browser Storage CORS."""
    rows = _rest(settings, "GET", "media_assets", params={
        "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}", "kind": "eq.image",
        "bucket_id": "eq.studio-media",
        "select": "object_path,mime_type,file_size_bytes", "limit": "1",
    }) or []
    if not rows:
        raise HTTPException(status_code=404, detail="Изображение не найдено в вашей личной галерее.")
    row = rows[0]
    object_path = row.get("object_path")
    mime_type = row.get("mime_type")
    if (not isinstance(object_path, str) or not object_path.startswith(f"{owner_id}/images/")
            or mime_type not in REFERENCE_IMAGE_MIME_TYPES):
        raise HTTPException(status_code=404, detail="Эталонное изображение недоступно.")
    expected_size = row.get("file_size_bytes")
    if isinstance(expected_size, int) and expected_size > REFERENCE_IMAGE_MAX_BYTES:
        raise HTTPException(status_code=413, detail="Эталонное изображение превышает 5 МБ.")
    url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/studio-media/{object_path}"
    try:
        chunks: list[bytes] = []
        total_bytes = 0
        with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0)) as client:
            with client.stream("GET", url, headers=_headers(settings, mime_type)) as response:
                response.raise_for_status()
                content_length = response.headers.get("Content-Length")
                if content_length and content_length.isdigit() and int(content_length) > REFERENCE_IMAGE_MAX_BYTES:
                    raise HTTPException(status_code=413, detail="Эталонное изображение должно быть не больше 5 МБ.")
                for chunk in response.iter_bytes():
                    total_bytes += len(chunk)
                    if total_bytes > REFERENCE_IMAGE_MAX_BYTES:
                        raise HTTPException(status_code=413, detail="Эталонное изображение должно быть не больше 5 МБ.")
                    chunks.append(chunk)
        content = b"".join(chunks)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Файл эталона не найден в хранилище.") from exc
        raise HTTPException(status_code=502, detail="Не удалось получить эталон из личного хранилища.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Личное хранилище временно недоступно.") from exc
    if not content:
        raise HTTPException(status_code=404, detail="Файл эталона пуст или недоступен.")
    return content, mime_type


def list_saved_images(settings: Settings, owner_id: str, limit: int = 40) -> list[dict]:
    """Return only the caller's image metadata with short-lived private playback URLs."""
    rows = _rest(settings, "GET", "media_assets", params={
        "owner_id": f"eq.{owner_id}", "kind": "eq.image",
        "bucket_id": "eq.studio-media",
        "select": "id,generation_job_id,object_path,mime_type,file_size_bytes,metadata,created_at",
        "order": "created_at.desc", "limit": str(max(1, min(limit, 60))),
    }) or []
    favorite_rows = _rest(settings, "GET", "media_asset_favorites", params={
        "owner_id": f"eq.{owner_id}", "select": "asset_id",
    }) or []
    favorite_ids = {str(item.get("asset_id")) for item in favorite_rows}
    results = []
    for row in rows:
        path = row.get("object_path")
        if not isinstance(path, str) or not path.startswith(f"{owner_id}/images/"):
            continue
        try:
            url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/sign/studio-media/{path}"
            with httpx.Client(timeout=15.0) as client:
                response = client.post(url, json={"expiresIn": 1800}, headers=_headers(settings))
                response.raise_for_status()
                signed = response.json()
            signed_path = signed.get("signedURL") or signed.get("signedUrl")
            if not isinstance(signed_path, str) or not signed_path:
                continue
            image_url = signed_path if signed_path.startswith("http") else settings.supabase_url.rstrip("/") + "/storage/v1" + signed_path
        except (httpx.HTTPError, ValueError):
            continue
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        results.append({
            "id": row["id"], "generation_job_id": row.get("generation_job_id"),
            "image_url": image_url, "mime_type": row.get("mime_type"),
            "file_size_bytes": row.get("file_size_bytes"),
            "prompt": metadata.get("prompt", ""),
            "aspect_ratio": metadata.get("aspect_ratio"),
            "image_size": metadata.get("image_size"),
            "created_at": row.get("created_at"),
            "is_favorite": str(row.get("id")) in favorite_ids,
        })
    return results


def set_image_favorite(settings: Settings, owner_id: str, asset_id: str, is_favorite: bool) -> dict:
    """Change only the caller's favorite relation; never modify or delete the media asset."""
    owned = _rest(settings, "GET", "media_assets", params={
        "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}",
        "kind": "eq.image", "select": "id", "limit": "1",
    }) or []
    if not owned:
        raise HTTPException(status_code=404, detail="Изображение не найдено в вашей личной галерее.")
    relation = {"owner_id": owner_id, "asset_id": asset_id}
    if is_favorite:
        _rest(settings, "POST", "media_asset_favorites", json_body=relation,
              headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
    else:
        _rest(settings, "DELETE", "media_asset_favorites", params={
            "owner_id": f"eq.{owner_id}", "asset_id": f"eq.{asset_id}",
        })
    return {"asset_id": asset_id, "is_favorite": is_favorite}


def list_image_collections(settings: Settings, owner_id: str) -> list[dict]:
    collections = _rest(settings, "GET", "media_asset_collections", params={
        "owner_id": f"eq.{owner_id}", "select": "id,name,created_at",
        "order": "created_at.desc", "limit": "100",
    }) or []
    items = _rest(settings, "GET", "media_asset_collection_items", params={
        "owner_id": f"eq.{owner_id}", "select": "collection_id,asset_id",
    }) or []
    counts: dict[str, int] = {}
    for item in items:
        key = str(item.get("collection_id"))
        counts[key] = counts.get(key, 0) + 1
    return [{**row, "image_count": counts.get(str(row.get("id")), 0)} for row in collections]


def create_image_collection(settings: Settings, owner_id: str, name: str) -> dict:
    clean_name = " ".join(name.split()).strip()
    if not clean_name or len(clean_name) > 60:
        raise HTTPException(status_code=422, detail="Название коллекции должно содержать от 1 до 60 символов.")
    created = _rest(settings, "POST", "media_asset_collections",
                    json_body={"owner_id": owner_id, "name": clean_name},
                    headers={"Prefer": "return=representation"})
    if not created:
        raise HTTPException(status_code=409, detail="Не удалось создать коллекцию. Возможно, такое название уже существует.")
    return {**created[0], "image_count": 0}


def add_image_to_collection(settings: Settings, owner_id: str, collection_id: str, asset_id: str) -> dict:
    collection = _rest(settings, "GET", "media_asset_collections", params={
        "id": f"eq.{collection_id}", "owner_id": f"eq.{owner_id}", "select": "id", "limit": "1",
    }) or []
    if not collection:
        raise HTTPException(status_code=404, detail="Личная коллекция не найдена.")
    asset = _rest(settings, "GET", "media_assets", params={
        "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}", "kind": "eq.image",
        "select": "id", "limit": "1",
    }) or []
    if not asset:
        raise HTTPException(status_code=404, detail="Изображение не найдено в вашей личной галерее.")
    _rest(settings, "POST", "media_asset_collection_items",
          json_body={"owner_id": owner_id, "collection_id": collection_id, "asset_id": asset_id},
          headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
    return {"collection_id": collection_id, "asset_id": asset_id, "added": True}


def remove_image_from_collection(settings: Settings, owner_id: str, collection_id: str, asset_id: str) -> dict:
    collection = _rest(settings, "GET", "media_asset_collections", params={
        "id": f"eq.{collection_id}", "owner_id": f"eq.{owner_id}", "select": "id", "limit": "1",
    }) or []
    if not collection:
        raise HTTPException(status_code=404, detail="Личная коллекция не найдена.")
    _rest(settings, "DELETE", "media_asset_collection_items", params={
        "owner_id": f"eq.{owner_id}", "collection_id": f"eq.{collection_id}", "asset_id": f"eq.{asset_id}",
    })
    return {"collection_id": collection_id, "asset_id": asset_id, "added": False}


def list_image_collection_assets(settings: Settings, owner_id: str, collection_id: str) -> list[dict]:
    """Return signed URLs only for images in a collection owned by the caller."""
    collection = _rest(settings, "GET", "media_asset_collections", params={
        "id": f"eq.{collection_id}", "owner_id": f"eq.{owner_id}",
        "select": "id", "limit": "1",
    }) or []
    if not collection:
        raise HTTPException(status_code=404, detail="Личная коллекция не найдена.")
    items = _rest(settings, "GET", "media_asset_collection_items", params={
        "owner_id": f"eq.{owner_id}", "collection_id": f"eq.{collection_id}",
        "select": "asset_id",
    }) or []
    asset_ids = {str(item.get("asset_id")) for item in items}
    if not asset_ids:
        return []
    assets = list_saved_images(settings, owner_id, limit=60)
    return [asset for asset in assets if str(asset.get("id")) in asset_ids]


def list_image_version_groups(settings: Settings, owner_id: str) -> list[dict]:
    groups = _rest(settings, "GET", "media_asset_version_groups", params={
        "owner_id": f"eq.{owner_id}", "select": "id,title,created_at",
        "order": "created_at.desc", "limit": "100",
    }) or []
    versions = _rest(settings, "GET", "media_asset_versions", params={
        "owner_id": f"eq.{owner_id}", "select": "version_group_id,version_number",
        "order": "version_number.desc",
    }) or []
    counts: dict[str, int] = {}
    latest: dict[str, int] = {}
    for version in versions:
        key = str(version.get("version_group_id"))
        counts[key] = counts.get(key, 0) + 1
        latest[key] = max(latest.get(key, 0), int(version.get("version_number") or 0))
    return [{**group, "version_count": counts.get(str(group.get("id")), 0),
             "latest_version": latest.get(str(group.get("id")), 0)} for group in groups]


def create_image_version_group(settings: Settings, owner_id: str, asset_id: str, title: str) -> dict:
    clean_title = " ".join(title.split()).strip()
    if not clean_title or len(clean_title) > 80:
        raise HTTPException(status_code=422, detail="Название истории должно содержать от 1 до 80 символов.")
    asset = _rest(settings, "GET", "media_assets", params={
        "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}", "kind": "eq.image",
        "select": "id", "limit": "1",
    }) or []
    if not asset:
        raise HTTPException(status_code=404, detail="Изображение не найдено в вашей личной галерее.")
    created = _rest(settings, "POST", "media_asset_version_groups",
                    json_body={"owner_id": owner_id, "title": clean_title},
                    headers={"Prefer": "return=representation"})
    if not created:
        raise HTTPException(status_code=502, detail="Не удалось создать историю изображения.")
    group_id = str(created[0]["id"])
    _rest(settings, "POST", "media_asset_versions", json_body={
        "owner_id": owner_id, "version_group_id": group_id, "asset_id": asset_id,
        "version_number": 1, "label": "Оригинал",
    }, headers={"Prefer": "return=minimal"})
    return {"id": group_id, "title": clean_title, "version_count": 1, "latest_version": 1}


def add_image_version(settings: Settings, owner_id: str, group_id: str, asset_id: str, label: str | None = None) -> dict:
    group = _rest(settings, "GET", "media_asset_version_groups", params={
        "id": f"eq.{group_id}", "owner_id": f"eq.{owner_id}", "select": "id", "limit": "1",
    }) or []
    if not group:
        raise HTTPException(status_code=404, detail="История изображения не найдена.")
    asset = _rest(settings, "GET", "media_assets", params={
        "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}", "kind": "eq.image",
        "select": "id", "limit": "1",
    }) or []
    if not asset:
        raise HTTPException(status_code=404, detail="Изображение не найдено в вашей личной галерее.")
    existing = _rest(settings, "GET", "media_asset_versions", params={
        "owner_id": f"eq.{owner_id}", "version_group_id": f"eq.{group_id}",
        "asset_id": f"eq.{asset_id}", "select": "version_number,label", "limit": "1",
    }) or []
    if existing:
        return {"version_group_id": group_id, "asset_id": asset_id,
                "version_number": existing[0]["version_number"], "already_added": True}
    current = _rest(settings, "GET", "media_asset_versions", params={
        "owner_id": f"eq.{owner_id}", "version_group_id": f"eq.{group_id}",
        "select": "version_number", "order": "version_number.desc", "limit": "1",
    }) or []
    next_number = int(current[0]["version_number"]) + 1 if current else 1
    clean_label = " ".join(label.split()).strip()[:80] if isinstance(label, str) else ""
    _rest(settings, "POST", "media_asset_versions", json_body={
        "owner_id": owner_id, "version_group_id": group_id, "asset_id": asset_id,
        "version_number": next_number, "label": clean_label or f"Вариант {next_number}",
    }, headers={"Prefer": "resolution=merge-duplicates,return=minimal"})
    return {"version_group_id": group_id, "asset_id": asset_id, "version_number": next_number}


def list_image_versions(settings: Settings, owner_id: str, group_id: str) -> list[dict]:
    group = _rest(settings, "GET", "media_asset_version_groups", params={
        "id": f"eq.{group_id}", "owner_id": f"eq.{owner_id}", "select": "id", "limit": "1",
    }) or []
    if not group:
        raise HTTPException(status_code=404, detail="История изображения не найдена.")
    rows = _rest(settings, "GET", "media_asset_versions", params={
        "owner_id": f"eq.{owner_id}", "version_group_id": f"eq.{group_id}",
        "select": "asset_id,version_number,label,created_at", "order": "version_number.asc",
        "limit": "100",
    }) or []
    assets = list_saved_images(settings, owner_id, limit=60)
    by_id = {str(asset.get("id")): asset for asset in assets}
    return [{**row, **by_id[str(row["asset_id"])]} for row in rows if str(row.get("asset_id")) in by_id]
