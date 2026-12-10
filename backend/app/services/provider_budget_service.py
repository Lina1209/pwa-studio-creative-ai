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
