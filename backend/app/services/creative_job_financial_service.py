from __future__ import annotations

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers

_ALLOWED_PROVIDERS = {"deepseek", "openai", "anthropic", "gemini", "kling"}


def _rpc(settings: Settings, name: str, payload: dict) -> dict:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Creative financial storage is not configured.")
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/{name}"
    try:
        response = httpx.post(
            url,
            headers=service_role_headers(settings.supabase_service_role_key),
            json=payload,
            timeout=8.0,
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            raise ValueError("invalid_creative_financial_rpc_result")
        return rows[0]
    except httpx.HTTPStatusError as exc:
        body = (exc.response.text or "").lower()
        if "insufficient_credits" in body:
            raise HTTPException(status_code=402, detail="Недостаточно кредитов для этой генерации.") from exc
        if "idempotency_conflict" in body:
            raise HTTPException(status_code=409, detail="Ключ операции уже использован с другими параметрами.") from exc
        if "not_found" in body:
            raise HTTPException(status_code=404, detail="Творческое задание или финансовый резерв не найден.") from exc
        if "already_finalized" in body or "reservation_released" in body:
            raise HTTPException(status_code=409, detail="Финансовая операция уже завершена.") from exc
        raise HTTPException(status_code=503, detail="Не удалось подтвердить финансовую операцию генерации.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Финансовая система недоступна; генерация остановлена.") from exc


def reserve_creative_job_financials(
    settings: Settings, *, owner_id: str, generation_job_id: str, quote_id: str,
    idempotency_key: str, provider: str, estimated_credits: int,
    price_version: str, estimated_cost_usd: float, operation_type: str,
    operation_snapshot: dict | None = None,
) -> dict:
    try:
        owner_id = str(UUID(owner_id))
        generation_job_id = str(UUID(generation_job_id))
        quote_id = str(UUID(quote_id))
        idempotency_key = str(UUID(idempotency_key))
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="Для творческой операции нужны корректные UUID.") from exc
    provider = provider.strip().lower()
    if provider not in _ALLOWED_PROVIDERS:
        raise HTTPException(status_code=422, detail="Неподдерживаемый AI-провайдер.")
    if type(estimated_credits) is not int or estimated_credits <= 0:
        raise HTTPException(status_code=422, detail="Стоимость в кредитах должна быть положительным целым числом.")
    if not isinstance(estimated_cost_usd, (int, float)) or isinstance(estimated_cost_usd, bool) or estimated_cost_usd <= 0:
        raise HTTPException(status_code=422, detail="Смета провайдера должна быть положительной.")
    if not price_version or not operation_type:
        raise HTTPException(status_code=422, detail="Не указана версия цены или тип операции.")
    return _rpc(settings, "reserve_creative_job_financials", {
        "p_owner_id": owner_id,
        "p_generation_job_id": generation_job_id,
        "p_quote_id": quote_id,
        "p_idempotency_key": idempotency_key,
        "p_provider": provider,
        "p_estimated_credits": estimated_credits,
        "p_price_version": price_version,
        "p_estimated_cost_usd": estimated_cost_usd,
        "p_operation_type": operation_type,
        "p_operation_snapshot": operation_snapshot or {},
    })


def finish_creative_job_financials(
    settings: Settings, *, quote_id: str, status: str,
    actual_cost_usd: float | None = None, note: str | None = None,
    cost_basis: str = "actual",
) -> dict:
    try:
        quote_id = str(UUID(quote_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="Некорректный quote_id.") from exc
    if status not in {"uncertain", "settled", "released"}:
        raise HTTPException(status_code=422, detail="Недопустимый итог финансовой операции.")
    if status == "settled":
        if not isinstance(actual_cost_usd, (int, float)) or isinstance(actual_cost_usd, bool) or actual_cost_usd < 0:
            raise HTTPException(status_code=422, detail="Для списания нужна стоимость с явно указанным источником: фактическая или оценочная.")
        if cost_basis not in {"actual", "estimated"}:
            raise HTTPException(status_code=422, detail="Неизвестный тип расчётной стоимости.")
    elif actual_cost_usd is not None or cost_basis != "actual":
        raise HTTPException(status_code=422, detail="Стоимость допустима только при списании.")
    if note is not None and len(note) > 300:
        raise HTTPException(status_code=422, detail="Комментарий не должен превышать 300 символов.")
    return _rpc(settings, "finish_creative_job_financials", {
        "p_quote_id": quote_id,
        "p_status": status,
        "p_actual_cost_usd": actual_cost_usd,
        "p_note": note,
        "p_cost_basis": cost_basis,
    })
