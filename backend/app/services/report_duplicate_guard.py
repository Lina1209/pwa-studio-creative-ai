"""Atomic duplicate-report cooldown backed by a server-only Supabase RPC."""
import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


def guard_duplicate_report(settings: Settings, reporter_user_id: str, payload) -> None:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Report protection is not configured.")

    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/consume_report_duplicate_guard"
    try:
        response = httpx.post(
            url,
            json={
                "p_reporter_user_id": reporter_user_id,
                "p_reported_user_id": payload.reported_user_id,
                "p_category": payload.category,
                "p_content_reference": payload.content_reference,
                "p_cooldown_seconds": 86400,
            },
            headers=service_role_headers(settings.supabase_service_role_key, prefer=None),
            timeout=8.0,
        )
        response.raise_for_status()
        result = response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Report protection is temporarily unavailable.") from exc

    if isinstance(result, list):
        result = result[0] if result else {}
    if not isinstance(result, dict) or result.get("allowed") is not True:
        retry_after = result.get("retry_after_seconds", 86400) if isinstance(result, dict) else 86400
        try:
            retry_after = max(1, min(604800, int(retry_after)))
        except (TypeError, ValueError):
            retry_after = 86400
        raise HTTPException(
            status_code=409,
            detail="Вы уже отправляли такую жалобу. Повторная отправка будет доступна позже.",
            headers={"Retry-After": str(retry_after)},
        )
