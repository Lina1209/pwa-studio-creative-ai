import logging
from decimal import Decimal, InvalidOperation
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers
from app.services.ai_service import AIConfigurationError, ask_ai

logger = logging.getLogger(__name__)


def _rpc(settings: Settings, function_name: str, payload: dict):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="AI budget protection is not configured.")
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/{function_name}"
    try:
        response = httpx.post(
            url,
            json=payload,
            headers=service_role_headers(settings.supabase_service_role_key, prefer=None),
            timeout=8.0,
        )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        logger.error("AI budget RPC failed: function=%s status=%s", function_name, exc.response.status_code)
        raise HTTPException(status_code=503, detail="AI budget protection is temporarily unavailable.") from exc
    except httpx.HTTPError as exc:
        logger.error("AI budget RPC unavailable: function=%s error_type=%s", function_name, type(exc).__name__)
        raise HTTPException(status_code=503, detail="AI budget protection is temporarily unavailable.") from exc


def reserve_ai_budget(settings: Settings, *, request_id: UUID, user_id: str, endpoint: str) -> Decimal:
    try:
        reserve = Decimal(str(settings.ai_budget_reserve_usd))
        user_limit = Decimal(str(settings.ai_budget_user_daily_usd))
        global_limit = Decimal(str(settings.ai_budget_global_daily_usd))
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(status_code=503, detail="AI budget limits are invalid.") from exc

    result = _rpc(settings, "reserve_ai_budget", {
        "p_request_id": str(request_id),
        "p_user_id": user_id,
        "p_endpoint": endpoint,
        "p_reserved_usd": str(reserve),
        "p_user_daily_limit_usd": str(user_limit),
        "p_global_daily_limit_usd": str(global_limit),
        "p_max_inflight_per_user": settings.ai_budget_max_inflight_per_user,
    })
    if isinstance(result, list):
        result = result[0] if result else {}
    if not isinstance(result, dict) or result.get("allowed") is not True:
        reason = result.get("reason", "budget_unavailable") if isinstance(result, dict) else "budget_unavailable"
        if reason == "too_many_inflight":
            detail = "Слишком много одновременных AI-запросов. Подождите немного."
        elif reason in {"user_daily_budget", "global_daily_budget"}:
            detail = "Дневной лимит AI-генераций исчерпан. Попробуйте позже."
        else:
            detail = "AI-генерация временно недоступна: не удалось зарезервировать бюджет."
        raise HTTPException(status_code=429 if reason in {"too_many_inflight", "user_daily_budget", "global_daily_budget"} else 503, detail=detail)
    return reserve


def settle_ai_budget(settings: Settings, *, request_id: UUID, actual_cost_usd: Decimal | None,
                     reserved_cost_usd: Decimal) -> None:
    # If the provider omits cost metadata, charge the full reservation rather
    # than silently treating an unpriced request as free.
    cost = actual_cost_usd if actual_cost_usd is not None else reserved_cost_usd
    if not cost.is_finite() or cost < 0:
        raise HTTPException(status_code=503, detail="AI usage cost could not be verified.")
    result = _rpc(settings, "settle_ai_budget", {
        "p_request_id": str(request_id),
        "p_actual_usd": str(cost),
    })
    if result is not True:
        raise HTTPException(status_code=503, detail="AI budget reservation could not be finalized.")


def release_ai_budget(settings: Settings, *, request_id: UUID) -> None:
    result = _rpc(settings, "release_ai_budget", {"p_request_id": str(request_id)})
    if result is not True:
        logger.warning("AI budget reservation was not released: request_id=%s", request_id)



def execute_ai_with_budget(settings: Settings, *, request_id: UUID, user_id: str,
                           endpoint: str, messages: list[dict[str, str]]):
    if not settings.ai_budget_enforcement_enabled:
        raise HTTPException(status_code=503, detail="AI generation is disabled until budget protection is enabled.")
    reserved = reserve_ai_budget(
        settings, request_id=request_id, user_id=user_id, endpoint=endpoint
    )
    try:
        result = ask_ai(settings, messages)
    except AIConfigurationError:
        # Credential/provider configuration is validated before the network call,
        # so this failure is known not to have reached the billable provider.
        try:
            release_ai_budget(settings, request_id=request_id)
        except Exception:
            logger.exception("Could not release preflight-failed AI reservation: request_id=%s", request_id)
        raise
    except Exception:
        # Once the provider call may have started, an exception does not prove
        # that the provider did not complete or bill the request. Keep the
        # reservation active for operator reconciliation instead of risking
        # an unaccounted charge. This intentionally favors spend safety over
        # automatically freeing capacity after an ambiguous outcome.
        logger.exception(
            "AI provider outcome is uncertain; reservation retained for reconciliation: request_id=%s",
            request_id,
        )
        raise

    # If settlement fails, leave the reservation active. It continues consuming
    # budget until an operator reconciles it; never silently free an unpriced call.
    settle_ai_budget(
        settings,
        request_id=request_id,
        actual_cost_usd=result.cost_usd,
        reserved_cost_usd=reserved,
    )
    return result
