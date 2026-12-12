from __future__ import annotations

import httpx
from datetime import datetime, timezone
from uuid import UUID
from fastapi import HTTPException
from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


def _base(settings: Settings) -> tuple[str, dict]:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Кошелёк кредитов временно недоступен.")
    return settings.supabase_url.rstrip("/") + "/rest/v1", service_role_headers(settings.supabase_service_role_key)


def _rpc(settings: Settings, name: str, payload: dict):
    base, headers = _base(settings)
    try:
        response = httpx.post(f"{base}/rpc/{name}", headers=headers, json=payload, timeout=8.0)
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise ValueError("empty_credit_rpc_result")
        return rows[0]
    except httpx.HTTPStatusError as exc:
        body = (exc.response.text or "").lower()
        if "insufficient_credits" in body:
            raise HTTPException(status_code=402, detail="Недостаточно кредитов для этой операции.") from exc
        if "credit_reservation_conflict" in body:
            raise HTTPException(status_code=409, detail="Ключ операции уже использован с другими параметрами.") from exc
        if "credit_reservation_released" in body or "credit_reservation_already_finalized" in body:
            raise HTTPException(status_code=409, detail="Резерв кредитов уже завершён. Создайте новую оценку.") from exc
        if "credit_refund_conflict" in body:
            raise HTTPException(status_code=409, detail="Ключ возврата уже использован с другими параметрами.") from exc
        if "credit_refund_requires_settled" in body:
            raise HTTPException(status_code=409, detail="Возврат возможен только после подтверждённого списания.") from exc
        if "credit_reservation_not_found" in body:
            raise HTTPException(status_code=404, detail="Операция с таким номером не найдена.") from exc
        if "credit_actual_settlement_conflict" in body or "actual_credit_cost_exceeds_reservation" in body:
            raise HTTPException(status_code=409, detail="Фактическое списание не совпадает с подтверждённым резервом.") from exc
        raise HTTPException(status_code=503, detail="Не удалось подтвердить операцию с кредитами.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Кошелёк кредитов недоступен; операция остановлена.") from exc


def reserve_credits(settings: Settings, *, user_id: str, quote_id: str, idempotency_key: str,
                    amount_credits: int, price_version: str, operation_type: str,
                    operation_snapshot: dict | None = None):
    if type(amount_credits) is not int or amount_credits <= 0:
        raise HTTPException(status_code=422, detail="Стоимость операции должна быть положительным целым числом кредитов.")
    try:
        quote_id = str(UUID(quote_id))
        idempotency_key = str(UUID(idempotency_key))
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="Для резерва нужны корректные UUID quote_id и idempotency_key.") from exc
    return _rpc(settings, "reserve_studio_credits", {
        "p_user_id": user_id, "p_quote_id": quote_id, "p_idempotency_key": idempotency_key,
        "p_amount_credits": amount_credits, "p_price_version": price_version,
        "p_operation_type": operation_type, "p_operation_snapshot": operation_snapshot or {},
    })


def finish_credit_reservation(settings: Settings, *, quote_id: str, status: str, reason: str | None = None):
    if status not in {"settled", "released"}:
        raise HTTPException(status_code=422, detail="Недопустимый итоговый статус резерва.")
    return _rpc(settings, "finish_studio_credit_reservation", {
        "p_quote_id": quote_id, "p_status": status, "p_reason": reason,
    })


def grant_credits(settings: Settings, *, user_id: str, lot_type: str, credits: int,
                  expires_at: str | None, source_ref: str, actor_user_id: str, idempotency_key: str):
    if type(credits) is not int or credits <= 0 or not source_ref or not idempotency_key:
        raise HTTPException(status_code=422, detail="Некорректное начисление кредитов.")
    return _rpc(settings, "grant_studio_credits", {
        "p_user_id": user_id, "p_lot_type": lot_type, "p_credits": credits,
        "p_expires_at": expires_at, "p_source_ref": source_ref,
        "p_actor_user_id": actor_user_id, "p_idempotency_key": idempotency_key,
    })


def get_credit_balance(settings: Settings, user_id: str):
    base, headers = _base(settings)
    try:
        response = httpx.get(f"{base}/credit_lots", headers=headers, params={
            "select": "lot_type,granted_credits,remaining_credits,reserved_credits,expires_at,created_at",
            "user_id": f"eq.{user_id}", "remaining_credits": "gt.0",
            "or": f"(expires_at.is.null,expires_at.gt.{datetime.now(timezone.utc).isoformat()})",
            "order": "expires_at.asc.nullslast,created_at.asc",
        }, timeout=8.0)
        response.raise_for_status()
        lots = response.json()
        if not isinstance(lots, list):
            raise ValueError("invalid_credit_lots")
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Не удалось прочитать баланс кредитов.") from exc
    categories = {}
    available = reserved = 0
    for lot in lots:
        remaining = int(lot["remaining_credits"])
        held = int(lot["reserved_credits"])
        available += remaining - held
        reserved += held
        item = categories.setdefault(lot["lot_type"], {"available": 0, "reserved": 0})
        item["available"] += remaining - held
        item["reserved"] += held
    return {"available_credits": available, "reserved_credits": reserved,
            "total_unspent_credits": available + reserved, "by_type": categories,
            "lots": lots}


def list_credit_ledger(settings: Settings, user_id: str, *, limit: int = 50, offset: int = 0):
    if type(limit) is not int or limit < 1 or limit > 100 or type(offset) is not int or offset < 0 or offset > 100000:
        raise HTTPException(status_code=422, detail="Некорректные параметры истории кредитов.")
    base, headers = _base(settings)
    try:
        response = httpx.get(f"{base}/credit_ledger", headers=headers, params={
            "select": "id,entry_type,amount_credits,description,metadata,created_at,reservation_id",
            "user_id": f"eq.{user_id}", "order": "created_at.desc,id.desc",
            "limit": str(limit), "offset": str(offset),
        }, timeout=8.0)
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list):
            raise ValueError("invalid_credit_ledger")
        return rows
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Не удалось прочитать историю кредитов.") from exc


def expire_credit_lots(settings: Settings, *, batch_size: int = 100):
    if type(batch_size) is not int or batch_size < 1 or batch_size > 500:
        raise HTTPException(status_code=422, detail="Размер пакета должен быть от 1 до 500.")
    return _rpc(settings, "expire_studio_credit_lots", {"p_batch_size": batch_size})


def refund_credit_reservation(settings: Settings, *, quote_id: str, actor_user_id: str,
                              reason: str, idempotency_key: str):
    if not reason or len(reason.strip()) < 3 or len(reason) > 500:
        raise HTTPException(status_code=422, detail="Укажите причину возврата от 3 до 500 символов.")
    if not idempotency_key or len(idempotency_key) < 8 or len(idempotency_key) > 200:
        raise HTTPException(status_code=422, detail="Некорректный ключ идемпотентности.")
    return _rpc(settings, "refund_studio_credit_reservation", {
        "p_quote_id": quote_id, "p_actor_user_id": actor_user_id,
        "p_reason": reason.strip(), "p_idempotency_key": idempotency_key,
    })


def settle_credit_reservation_actual(settings: Settings, *, quote_id: str,
                                     actual_credits: int, reason: str):
    if type(actual_credits) is not int or actual_credits < 0:
        raise HTTPException(status_code=422, detail="Фактическое списание должно быть целым неотрицательным числом.")
    if not isinstance(reason, str) or len(reason) > 200:
        raise HTTPException(status_code=422, detail="Некорректное основание списания.")
    try:
        quote_id = str(UUID(quote_id))
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="Некорректный quote_id.") from exc
    return _rpc(settings, "settle_studio_credit_reservation_actual", {
        "p_quote_id": quote_id, "p_actual_credits": actual_credits, "p_reason": reason,
    })
