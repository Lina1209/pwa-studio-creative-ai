"""Financial reservations for Gemini-backed audio generation.

Internal PWA Studio credits and customer quotas are separate from this ledger.
Every Gemini TTS/Lyria request must reserve external provider spend, including
requests made by the configured owner.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_UP
from uuid import uuid4

from fastapi import HTTPException

from app.core.config import Settings
from app.services.provider_budget_service import (
    finish_provider_spend,
    reserve_provider_spend,
)

USD_QUANTUM = Decimal("0.000001")
RESERVATION_MARGIN = Decimal("1.25")


def reserve_gemini_audio_spend(
    settings: Settings,
    *,
    user_id: str,
    estimated_cost_usd: float | Decimal,
    operation: str,
    model: str,
) -> dict:
    """Reserve 125% of the conservative estimate before contacting Gemini.

    A fresh UUID is intentionally distinct from the SHA-256 customer quote ID:
    the provider-spend RPC requires a UUID and is idempotent on that identifier.
    """
    try:
        estimate = Decimal(str(estimated_cost_usd))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Не удалось проверить оценку расходов Gemini. Запрос остановлен.",
        ) from exc
    if not estimate.is_finite() or estimate <= 0 or not user_id:
        raise HTTPException(
            status_code=503,
            detail="Нет корректной оценки или владельца финансового резерва. Запрос остановлен.",
        )

    reserve_amount = (estimate * RESERVATION_MARGIN).quantize(
        USD_QUANTUM, rounding=ROUND_UP
    )
    if reserve_amount <= 0:
        reserve_amount = USD_QUANTUM
    reservation_id = str(uuid4())

    # Mandatory for owner and non-owner alike. This uses the shared Gemini
    # provider budget; it does not modify or bypass any financial control.
    reserve_provider_spend(
        settings,
        "gemini",
        reservation_id,
        user_id,
        float(reserve_amount),
    )
    return {
        "quote_id": reservation_id,
        "provider": "gemini",
        "operation": operation,
        "model": model,
        "estimated_cost_usd": str(estimate),
        "reserved_usd": str(reserve_amount),
    }


def settle_gemini_audio_spend(
    settings: Settings,
    reservation: dict,
    *,
    actual_cost_usd: float | Decimal | None,
    note: str,
) -> None:
    """Settle confirmed provider success; use the reserved ceiling if usage is absent."""
    amount = reservation["reserved_usd"] if actual_cost_usd is None else actual_cost_usd
    try:
        actual = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Не удалось подтвердить сумму расходов Gemini.",
        ) from exc
    if not actual.is_finite() or actual < 0:
        raise HTTPException(
            status_code=503,
            detail="Некорректная сумма расходов Gemini.",
        )
    finish_provider_spend(
        settings,
        reservation["quote_id"],
        "settled",
        actual_cost_usd=float(actual),
        note=(note or "gemini_audio_success")[:300],
    )


def mark_gemini_audio_spend_uncertain(
    settings: Settings,
    reservation: dict,
    *,
    note: str,
) -> None:
    """Keep the full reservation counted when provider acceptance is ambiguous."""
    finish_provider_spend(
        settings,
        reservation["quote_id"],
        "uncertain",
        note=(note or "gemini_audio_submission_uncertain")[:300],
    )


def release_gemini_audio_spend(
    settings: Settings,
    reservation: dict,
    *,
    note: str,
) -> None:
    """Release only when the caller has proven Gemini was not contacted/accepted."""
    finish_provider_spend(
        settings,
        reservation["quote_id"],
        "released",
        note=(note or "gemini_audio_not_submitted")[:300],
    )
