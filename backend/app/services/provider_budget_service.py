from __future__ import annotations
import httpx
from fastapi import HTTPException
from app.core.config import Settings
from app.services.supabase_rest import service_role_headers

def _rpc(settings: Settings, name: str, payload: dict):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Финансовая защита не настроена. Генерация остановлена.")
    try:
        response=httpx.post(f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/{name}",
            headers=service_role_headers(settings.supabase_service_role_key),
            json=payload,timeout=8.0)
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        body=(exc.response.text or "").lower()
        if "provider_daily_budget_exceeded" in body:
            raise HTTPException(status_code=429,detail="Достигнут дневной бюджет этого AI-провайдера. Генерация приостановлена.") from exc
        if "provider_monthly_budget_exceeded" in body:
            raise HTTPException(status_code=429,detail="Достигнут месячный бюджет этого AI-провайдера. Генерация приостановлена.") from exc
        if "spend_reservation_released" in body:
            raise HTTPException(status_code=409,detail="Этот финансовый резерв уже освобождён. Запросите новую оценку.") from exc
        if "provider_budget_disabled" in body:
            raise HTTPException(status_code=503,detail="Бюджет провайдера отключён владельцем. Генерация приостановлена.") from exc
        raise HTTPException(status_code=503,detail="Не удалось подтвердить финансовый резерв. Генерация остановлена.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503,detail="Финансовая защита недоступна. Генерация остановлена.") from exc

def reserve_provider_spend(settings: Settings, provider: str, quote_id: str, owner_id: str, amount_usd: float):
    rows=_rpc(settings,"reserve_studio_provider_spend",{
        "p_provider":provider,"p_quote_id":quote_id,"p_owner_id":owner_id,"p_amount_usd":amount_usd})
    if not isinstance(rows,list) or not rows:
        raise HTTPException(status_code=503,detail="Финансовый резерв не подтверждён.")
    return rows[0]

def finish_provider_spend(settings: Settings, quote_id: str, status: str, actual_cost_usd: float | None = None, note: str | None = None):
    rows=_rpc(settings,"finish_studio_provider_spend",{
        "p_quote_id":quote_id,"p_status":status,"p_actual_cost_usd":actual_cost_usd,"p_note":note})
    if not isinstance(rows,list) or not rows:
        raise HTTPException(status_code=503,detail="Не удалось завершить учёт расходов.")
    return rows[0]

def list_provider_budgets(settings: Settings):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503,detail="Финансовая защита не настроена.")
    try:
        response=httpx.get(f"{settings.supabase_url.rstrip('/')}/rest/v1/studio_provider_budgets",
            headers=service_role_headers(settings.supabase_service_role_key),
            params={"select":"provider,daily_limit_usd,monthly_limit_usd,enabled,updated_at,updated_by","order":"provider.asc"},
            timeout=8.0)
        response.raise_for_status()
        rows=response.json()
        if not isinstance(rows,list): raise ValueError("invalid_budget_response")
        return rows
    except (httpx.HTTPError,ValueError) as exc:
        raise HTTPException(status_code=503,detail="Не удалось прочитать бюджеты провайдеров.") from exc

def update_provider_budget(settings: Settings, provider: str, actor_id: str, daily_limit_usd, monthly_limit_usd, enabled: bool):
    from decimal import Decimal, InvalidOperation
    if provider not in {"deepseek","openai","anthropic","gemini","kling","google_speech"} or type(enabled) is not bool:
        raise HTTPException(status_code=422,detail="Некорректные настройки бюджета.")
    try:
        daily=Decimal(str(daily_limit_usd)); monthly=Decimal(str(monthly_limit_usd))
        if not daily.is_finite() or not monthly.is_finite() or daily <= 0 or monthly < daily:
            raise ValueError("invalid_limits")
    except (InvalidOperation,ValueError) as exc:
        raise HTTPException(status_code=422,detail="Месячный лимит должен быть не меньше дневного, оба лимита — больше нуля.") from exc
    rows=_rpc(settings,"update_studio_provider_budget",{
        "p_provider":provider,"p_daily_limit_usd":str(daily),"p_monthly_limit_usd":str(monthly),
        "p_enabled":enabled,"p_actor_user_id":actor_id})
    if not isinstance(rows,list) or not rows:
        raise HTTPException(status_code=503,detail="Изменение бюджета не подтверждено.")
    return rows[0]


def list_provider_spend_reservations(
    settings: Settings, *, provider: str | None = None, status: str | None = None,
    limit: int = 50, offset: int = 0,
):
    """Read-only owner journal for provider spend reservations and settlements."""
    allowed_providers = {"deepseek", "openai", "anthropic", "gemini", "kling", "google_speech"}
    allowed_statuses = {"reserved", "settled", "uncertain", "released"}
    if provider is not None and provider not in allowed_providers:
        raise HTTPException(status_code=422, detail="Неизвестный AI-провайдер.")
    if status is not None and status not in allowed_statuses:
        raise HTTPException(status_code=422, detail="Неизвестный статус финансового резерва.")
    if type(limit) is not int or limit < 1 or limit > 100 or type(offset) is not int or offset < 0 or offset > 100000:
        raise HTTPException(status_code=422, detail="Некорректные параметры пагинации.")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Финансовая защита не настроена.")
    params = {
        "select": "id,provider,quote_id,owner_id,amount_usd,status,created_at,settled_at,actual_cost_usd,note",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if provider is not None:
        params["provider"] = f"eq.{provider}"
    if status is not None:
        params["status"] = f"eq.{status}"
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/studio_spend_reservations",
            headers=service_role_headers(settings.supabase_service_role_key),
            params=params, timeout=8.0,
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            raise ValueError("invalid_spend_response")
        return rows
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Не удалось прочитать журнал расходов AI-провайдеров.") from exc
