import logging
from uuid import UUID

import httpx

from app.core.config import Settings
from app.services.ai_service import AIResult

logger = logging.getLogger(__name__)


def record_ai_usage(
    settings: Settings,
    *,
    user_id: str,
    request_id: UUID,
    endpoint: str,
    provider: str,
    result: AIResult,
) -> None:
    """Best-effort telemetry. Never stores prompts, replies, or credentials."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        logger.info("AI usage telemetry skipped: server-side Supabase credentials are not configured.")
        return

    payload = {
        "request_id": str(request_id),
        "user_id": user_id,
        "endpoint": endpoint,
        "provider": provider,
        "model": result.actual_model,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "total_tokens": result.total_tokens,
        "cost_usd": str(result.cost_usd) if result.cost_usd is not None else None,
        "cost_source": result.cost_source,
    }
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/ai_usage"
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    # New Supabase sb_secret_* keys are API keys, not JWTs. They must be
    # sent only via apikey; legacy service_role keys are JWTs and use both.
    if settings.supabase_service_role_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {settings.supabase_service_role_key}"
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.post(url, json=payload, headers=headers)
            response.raise_for_status()
    except Exception as exc:
        # Do not log request/response bodies, user content, or secret values.
        status_code = getattr(getattr(exc, "response", None), "status_code", "unavailable")
        logger.warning(
            "AI usage telemetry write failed: error_type=%s status_code=%s",
            type(exc).__name__,
            status_code,
        )


class GuestQuotaUnavailable(RuntimeError):
    """Raised when the persistent guest quota cannot be checked safely."""


def reserve_guest_chat_request(settings: Settings, *, user_id: str) -> bool:
    """Atomically reserve one guest chat request in Supabase before calling the AI provider."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise GuestQuotaUnavailable("Guest chat quota protection is not configured.")
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/reserve_guest_chat_request"
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Content-Type": "application/json",
    }
    if settings.supabase_service_role_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {settings.supabase_service_role_key}"
    try:
        with httpx.Client(timeout=5.0) as client:
            response = client.post(
                url,
                json={"p_user_id": user_id, "p_max_requests": 10, "p_window_seconds": 3600},
                headers=headers,
            )
            response.raise_for_status()
            result = response.json()
            if not isinstance(result, bool):
                raise GuestQuotaUnavailable("Guest quota RPC returned an unexpected response.")
            return result
    except GuestQuotaUnavailable:
        raise
    except Exception as exc:
        logger.warning("Guest quota reservation failed: error_type=%s", type(exc).__name__)
        raise GuestQuotaUnavailable("Guest chat quota protection is temporarily unavailable.") from exc
