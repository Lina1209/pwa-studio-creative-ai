"""Fail-closed orchestration for Kling cost quote and atomic queue admission.

The database RPC reserves provider spend for every account and internal credits
for ordinary customers only. This service does not submit to Kling; provider
submission belongs to a separately deployed worker.
"""
from __future__ import annotations

from uuid import UUID

from fastapi import HTTPException

from app.core.config import Settings
from app.services.creative_job_financial_service import _rpc
from app.services.kling_video_quote_service import quote_kling_video_cost
from app.services.token_budget_service import _is_configured_owner


def admit_kling_video_job(
    settings: Settings, *, owner_id: str, video_job_id: str,
    quote_id: str, idempotency_key: str, duration_seconds: int,
    resolution: str, dynamic_range: str = "sdr",
    operation_snapshot: dict | None = None,
) -> dict:
    """Atomically reserve financial ledgers and queue a prepared job, or fail closed."""
    try:
        owner = str(UUID(owner_id))
        job = str(UUID(video_job_id))
        quote = str(UUID(quote_id))
        idem = str(UUID(idempotency_key))
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=422, detail="Для видеозадания нужны корректные UUID.") from exc

    if not settings.kling_video_enabled or not settings.kling_api_key:
        raise HTTPException(status_code=503, detail="Kling отключён. Задание осталось в подготовке.")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Финансовая защита не настроена. Задание не поставлено в очередь.")

    quote_data = quote_kling_video_cost(
        duration_seconds=duration_seconds,
        resolution=resolution,
        dynamic_range=dynamic_range,
        unit_usd_rate=settings.kling_unit_usd_rate,
        price_version=settings.kling_price_version,
    )
    snapshot = operation_snapshot or {}
    if not isinstance(snapshot, dict) or len(str(snapshot)) > 12000:
        raise HTTPException(status_code=422, detail="Некорректный снимок параметров видеогенерации.")

    # The owner class is derived only from the canonical server-side UUID setting.
    # This flag waives internal studio credits only; the database still reserves
    # provider spend atomically and rejects admission if financial controls fail.
    owner_credit_exempt = _is_configured_owner(settings, owner)
    financial_snapshot = {
        **snapshot,
        "provider": "kling",
        "model": "kling-4.0-omni",
        "billing_units": quote_data["billing_units"],
        "resolution": resolution,
        "dynamic_range": dynamic_range,
        "duration_seconds": duration_seconds,
        "price_version": quote_data["price_version"],
        "cost_basis": "estimated",
        "owner_credit_exempt": owner_credit_exempt,
    }
    result = _rpc(settings, "admit_kling_video_generation_job", {
        "p_owner_id": owner,
        "p_video_job_id": job,
        "p_quote_id": quote,
        "p_idempotency_key": idem,
        "p_estimated_credits": quote_data["estimated_cost_credits"],
        "p_price_version": quote_data["price_version"],
        "p_estimated_cost_usd": quote_data["estimated_cost_usd"],
        "p_operation_snapshot": financial_snapshot,
    })
    return {
        **result,
        "quote": quote_data,
        "owner_credit_exempt": owner_credit_exempt,
        "provider_submission_enabled": False,
        "provider_submitted": False,
    }
