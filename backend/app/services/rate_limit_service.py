import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


def consume_community_rate_limit(settings: Settings, user_id: str, action: str) -> None:
    """Consume a server-defined atomic community rate-limit slot or fail closed."""
    if action not in {"report_submission", "direct_message"}:
        raise HTTPException(status_code=500, detail="Invalid community rate limit action.")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Community protection is temporarily unavailable.")

    try:
        response = httpx.post(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/consume_community_rate_limit",
            headers=service_role_headers(settings.supabase_service_role_key),
            json={"p_user_id": user_id, "p_action": action},
            timeout=8.0,
        )
        response.raise_for_status()
        allowed = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Community protection is temporarily unavailable.",
        ) from exc

    if allowed is not True:
        raise HTTPException(status_code=429, detail="Please wait before trying this action again.")
