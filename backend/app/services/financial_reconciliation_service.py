from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


def list_financial_reconciliation_candidates(
    settings: Settings, *, stale_after_minutes: int = 15, limit: int = 50
):
    """Read-only owner view of old credit/provider holds, correlated by quote_id."""
    if type(stale_after_minutes) is not int or not 5 <= stale_after_minutes <= 10080:
        raise HTTPException(status_code=422, detail="Порог проверки должен быть от 5 минут до 7 дней.")
    if type(limit) is not int or not 1 <= limit <= 100:
        raise HTTPException(status_code=422, detail="Размер выборки должен быть от 1 до 100.")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Финансовая сверка временно недоступна.")

    base = settings.supabase_url.rstrip("/") + "/rest/v1"
    headers = service_role_headers(settings.supabase_service_role_key)
    cutoff = (datetime.now(timezone.utc) - timedelta(minutes=stale_after_minutes)).isoformat()
    try:
        credit_response = httpx.get(
            f"{base}/credit_reservations",
            headers=headers,
            params={
                "select": "quote_id,user_id,amount_credits,status,operation_type,created_at",
                "status": "eq.reserved",
                "created_at": f"lte.{cutoff}",
                "order": "created_at.asc",
                "limit": str(limit),
            },
            timeout=8.0,
        )
        credit_response.raise_for_status()
        spend_response = httpx.get(
            f"{base}/studio_spend_reservations",
            headers=headers,
            params={
                "select": "quote_id,provider,owner_id,amount_usd,status,created_at,note",
                "created_at": f"lte.{cutoff}",
                "status": "in.(reserved,uncertain)",
                "order": "created_at.asc",
                "limit": str(limit),
            },
            timeout=8.0,
        )
        spend_response.raise_for_status()
        credit_rows, spend_rows = credit_response.json(), spend_response.json()
        if not isinstance(credit_rows, list) or not isinstance(spend_rows, list):
            raise ValueError("invalid_reconciliation_response")
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Не удалось получить данные для финансовой сверки.") from exc

    credits_by_quote = {str(row["quote_id"]): row for row in credit_rows}
    spend_by_quote = {str(row["quote_id"]): row for row in spend_rows}
    # The provider query is intentionally restricted to open states. Old settled/
    # released rows must not consume the bounded candidate window and hide live
    # holds. A settled provider row paired with a reserved credit row is still
    # surfaced as a missing provider reservation for manual review.
    open_spend_ids = {str(row["quote_id"]) for row in spend_rows}
    quote_ids = set(credits_by_quote) | open_spend_ids
    results = []
    for quote_id in quote_ids:
        credit = credits_by_quote.get(quote_id)
        spend = spend_by_quote.get(quote_id)
        timestamps = [row["created_at"] for row in (credit, spend) if row and row.get("created_at")]
        results.append({
            "quote_id": quote_id,
            "user_id": credit.get("user_id") if credit else (spend.get("owner_id") if spend else None),
            "operation_type": credit.get("operation_type") if credit else None,
            "provider": spend.get("provider") if spend else None,
            "credit_status": credit.get("status") if credit else "missing",
            "credits_held": credit.get("amount_credits") if credit else None,
            "provider_status": spend.get("status") if spend else "missing",
            "provider_usd_reserved": spend.get("amount_usd") if spend else None,
            "created_at": min(timestamps) if timestamps else None,
            "provider_note": spend.get("note") if spend else None,
            "needs_review": True,
            "review_reason": (
                "missing_credit_reservation" if credit is None else
                "missing_provider_reservation" if spend is None else
                "provider_outcome_uncertain" if spend.get("status") == "uncertain" else
                "provider_status_mismatch" if spend.get("status") in {"settled", "released"} else
                "stale_matching_reservations"
            ),
        })
    results.sort(key=lambda row: row["created_at"] or "", reverse=False)
    return {
        "read_only": True,
        "cutoff": cutoff,
        "stale_after_minutes": stale_after_minutes,
        "count": len(results),
        "items": results[:limit],
        "warning": "Список предназначен для проверки. Он не освобождает и не списывает резервы автоматически.",
    }
