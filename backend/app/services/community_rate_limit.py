"""Fail-closed atomic rate limits for public community actions."""
import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


ACTION_LIMITS = {
    # action: (rolling window seconds, maximum accepted events)
    "profile_search": (60, 12),
    "profile_view": (60, 30),
    "report_create": (86400, 5),
    "block_action": (60, 10),
}


def consume_community_rate_limit(settings: Settings, user_id: str, action: str) -> None:
    limits = ACTION_LIMITS.get(action)
    if limits is None:
        raise ValueError("Unknown community rate-limit action.")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Community protection is not configured.")

    window_seconds, max_events = limits
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/consume_community_rate_limit"
    try:
        response = httpx.post(
            url,
            json={
                "p_user_id": user_id,
                "p_action_key": action,
                "p_window_seconds": window_seconds,
                "p_max_events": max_events,
            },
            headers=service_role_headers(settings.supabase_service_role_key, prefer=None),
            timeout=8.0,
        )
        response.raise_for_status()
        result = response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=503, detail="Community protection is temporarily unavailable.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Community protection is temporarily unavailable.") from exc

    if isinstance(result, list):
        result = result[0] if result else {}
    if not isinstance(result, dict) or result.get("allowed") is not True:
        retry_after = result.get("retry_after_seconds", window_seconds) if isinstance(result, dict) else window_seconds
        try:
            retry_after = max(1, min(86400, int(retry_after)))
        except (TypeError, ValueError):
            retry_after = window_seconds
        raise HTTPException(
            status_code=429,
            detail="Слишком много действий. Пожалуйста, подождите перед повторной попыткой.",
            headers={"Retry-After": str(retry_after)},
        )
