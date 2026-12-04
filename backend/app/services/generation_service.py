from datetime import datetime, timezone
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings

ALLOWED_KINDS = {"image", "video", "speech", "music", "sound_effect", "render"}
ALLOWED_STATUSES = {"awaiting_confirmation", "queued", "processing", "succeeded", "failed", "cancelled"}


def generation_capabilities(settings: Settings) -> dict:
    """Report configured providers without claiming credentials have been live-tested."""
    speech_configured = bool(
        settings.gemini_api_key and settings.supabase_url and settings.supabase_service_role_key and settings.gemini_api_tier.strip().lower() == "paid"
    )
    music_configured = speech_configured
    image_configured = bool(settings.gemini_api_key and settings.supabase_url and settings.supabase_service_role_key and settings.gemini_api_tier.strip().lower() == "paid")
    video_configured = image_configured
    studios = [
        {"id": "speech", "label": "Генератор голоса", "job_kind": "speech",
         "status": "ready" if speech_configured else "provider_not_configured"},
        {"id": "music", "label": "Генератор музыки", "job_kind": "music", "status": "ready" if music_configured else "provider_not_configured"},
        {"id": "sound_effect", "label": "Звуковые эффекты", "job_kind": "sound_effect", "status": "provider_not_configured"},
        {"id": "image", "label": "Генератор изображений и аватаров", "job_kind": "image", "status": "ready" if image_configured else "provider_not_configured"},
        {"id": "video", "label": "Видеогенератор", "job_kind": "video", "status": "ready" if video_configured else "provider_not_configured"},
        {"id": "render", "label": "Сборка и рендер", "job_kind": "render", "status": "provider_not_configured"},
    ]
    return {
        "execution_enabled": speech_configured or image_configured or video_configured,
        "music_execution_enabled": music_configured,
        "image_execution_enabled": image_configured,
        "video_execution_enabled": video_configured,
        "provider_adapters_configured": speech_configured or image_configured or video_configured,
        "music_provider": "Google Lyria" if music_configured else None,
        "image_provider": "Google Gemini Nano Banana 2" if image_configured else None,
        "video_provider": "Google Gemini Omni Flash" if video_configured else None,
        "message": (
            "Провайдеры Google Speech, Lyria, Nano Banana и Omni Flash настроены по переменным сервера; реальный доступ проверяется только при запросе."
            if speech_configured else
            "Генераторы речи, музыки, изображений и видео ждут серверный ключ Gemini, подтверждённый платный API-уровень и личное хранилище Supabase."
        ),
        "studios": studios,
    }


def _headers(settings: Settings) -> dict[str, str]:
    key = settings.supabase_service_role_key
    if not settings.supabase_url or not key:
        raise HTTPException(status_code=503, detail="Generation storage is not configured on the server.")
    headers = {
        "apikey": key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    return headers


def _is_quote_replay_conflict(response: httpx.Response) -> bool:
    """Recognize only the single-use quote index violation; never expose DB details."""
    try:
        payload = response.json()
    except (ValueError, TypeError):
        return False
    if not isinstance(payload, dict) or payload.get("code") != "23505":
        return False
    details = " ".join(
        str(payload.get(key) or "")
        for key in ("message", "details", "hint")
    ).lower()
    return "quote_id" in details and "settings" in details


def _request(settings: Settings, method: str, path: str, **kwargs):
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/{path.lstrip('/')}"
    try:
        request_headers = _headers(settings)
        request_headers.update(kwargs.pop('headers', {}) or {})
        with httpx.Client(timeout=12.0) as client:
            response = client.request(method, url, headers=request_headers, **kwargs)
            response.raise_for_status()
            if response.status_code == 204 or not response.content:
                return None
            return response.json()
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        # The unique index is the final concurrency-safe guard. Translate its
        # conflict into a safe client response instead of leaking PostgREST data.
        if (
            method.upper() == "POST"
            and path.lstrip("/").split("?", 1)[0] == "generation_jobs"
            and _is_quote_replay_conflict(exc.response)
        ):
            raise HTTPException(
                status_code=409,
                detail="This generation estimate has already been used. Request a new estimate.",
            ) from exc
        # Never return the raw PostgREST response, which can contain internal details.
        raise HTTPException(status_code=502, detail="Generation storage rejected the request.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Generation storage is temporarily unavailable.") from exc


def _owned_project(settings: Settings, owner_id: str, project_id: UUID) -> None:
    rows = _request(
        settings, "GET", "projects",
        params={"id": f"eq.{project_id}", "owner_id": f"eq.{owner_id}", "select": "id", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Project not found.")


def create_generation_job(settings: Settings, owner_id: str, payload) -> dict:
    if payload.project_id:
        _owned_project(settings, owner_id, payload.project_id)
    kind = payload.kind
    if kind not in ALLOWED_KINDS:
        raise HTTPException(status_code=422, detail="Unsupported generation type.")
    record = {
        "id": str(uuid4()),
        "owner_id": owner_id,
        "project_id": str(payload.project_id) if payload.project_id else None,
        "scene_id": payload.scene_id,
        "kind": kind,
        "provider": None,
        "model": None,
        "status": "awaiting_confirmation",
        "prompt": payload.prompt.strip(),
        "settings": payload.settings,
        "estimated_cost_usd": None,
        "currency": "USD",
        "confirmation_required": True,
        "confirmed_at": None,
    }
    rows = _request(
        settings, "POST", "generation_jobs",
        json=record, headers={"Prefer": "return=representation"},
    )
    if not rows:
        raise HTTPException(status_code=502, detail="Could not create generation request.")
    return rows[0]


def list_generation_jobs(settings: Settings, owner_id: str, limit: int = 50) -> list[dict]:
    return _request(
        settings, "GET", "generation_jobs",
        params={
            "owner_id": f"eq.{owner_id}",
            "select": "id,project_id,scene_id,kind,status,prompt,settings,estimated_cost_usd,actual_cost_usd,currency,created_at,updated_at,completed_at,error_code,error_message",
            "order": "created_at.desc",
            "limit": str(max(1, min(limit, 100))),
        },
    ) or []


def get_generation_job(settings: Settings, owner_id: str, job_id: UUID) -> dict:
    rows = _request(
        settings, "GET", "generation_jobs",
        params={
            "id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}",
            "select": "id,project_id,scene_id,kind,status,prompt,settings,estimated_cost_usd,actual_cost_usd,currency,confirmation_required,confirmed_at,created_at,updated_at,completed_at,error_code,error_message",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Generation request not found.")
    return rows[0]


def confirm_generation_job(settings: Settings, owner_id: str, job_id: UUID) -> dict:
    current = get_generation_job(settings, owner_id, job_id)
    if current["status"] != "awaiting_confirmation":
        raise HTTPException(status_code=409, detail="Only a request awaiting confirmation can be confirmed.")
    now = datetime.now(timezone.utc).isoformat()
    rows = _request(
        settings, "PATCH", "generation_jobs",
        params={
            "id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}",
            "status": "eq.awaiting_confirmation",
        },
        json={"status": "queued", "confirmed_at": now, "updated_at": now},
        headers={"Prefer": "return=representation"},
    )
    if not rows:
        raise HTTPException(status_code=409, detail="The request changed before confirmation. Refresh and try again.")
    # Confirmation records consent only. A provider worker must be deployed before
    # queued jobs can become billable provider requests.
    return {**rows[0], "execution": "not_configured", "message": "Confirmation saved; no provider has been called."}


def cancel_generation_job(settings: Settings, owner_id: str, job_id: UUID) -> dict:
    current = get_generation_job(settings, owner_id, job_id)
    if current["status"] not in {"awaiting_confirmation", "queued"}:
        raise HTTPException(status_code=409, detail="This generation request can no longer be cancelled here.")
    now = datetime.now(timezone.utc).isoformat()
    rows = _request(
        settings, "PATCH", "generation_jobs",
        params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}", "status": f"eq.{current['status']}"},
        json={"status": "cancelled", "updated_at": now, "completed_at": now},
        headers={"Prefer": "return=representation"},
    )
    if not rows:
        raise HTTPException(status_code=409, detail="The request changed before cancellation. Refresh and try again.")
    return rows[0]
