from __future__ import annotations
from decimal import Decimal, ROUND_UP
from uuid import uuid4

from fastapi import HTTPException
from litellm import token_counter

from app.core.config import Settings
from app.services.provider_budget_service import reserve_provider_spend, finish_provider_spend
from app.services.credit_service import reserve_credits, finish_credit_reservation, settle_credit_reservation_actual
import logging

logger = logging.getLogger(__name__)
CREDITS_PER_USD = Decimal("100")
CREDIT_PRICE_VERSION = "usd-cent-v1"

# DeepSeek official rate card, USD per 1M tokens. Reserve at peak cache-miss rates.
# Official source: https://api-docs.deepseek.com/quick_start/pricing/
DEEPSEEK_RATES = {"deepseek-flash": (Decimal("0.30"), Decimal("1.20"))}
MAX_OUTPUT_TOKENS = 2048
USD_PER_MILLION = Decimal("1000000")


def _normalized_model(model: str) -> str:
    return model.strip().lower().split("/")[-1]


def reserve_text_request(settings: Settings, user_id: str, messages: list[dict[str, str]]):
    provider = settings.ai_provider.strip().lower()
    if provider == "ollama":
        return None
    if provider != "deepseek":
        raise HTTPException(status_code=503, detail="Для этой текстовой модели ещё не настроен проверенный тариф. Запрос временно остановлен для защиты бюджета.")
    rates = DEEPSEEK_RATES.get(_normalized_model(settings.ai_model))
    if rates is None:
        raise HTTPException(status_code=503, detail="Для выбранной модели DeepSeek нет подтверждённого тарифа. Запрос временно остановлен.")
    try:
        input_tokens = token_counter(model=settings.ai_model, messages=messages)
        if not isinstance(input_tokens, int) or input_tokens < 0:
            raise ValueError("invalid_token_count")
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Не удалось безопасно оценить размер запроса. Обращение к AI остановлено.") from exc
    input_rate, output_rate = rates
    maximum = ((Decimal(input_tokens) * input_rate) +
               (Decimal(MAX_OUTPUT_TOKENS) * output_rate)) / USD_PER_MILLION
    # Add a 25% safety margin for tokenizer/provider accounting differences.
    maximum *= Decimal("1.25")
    maximum = maximum.quantize(Decimal("0.000001"), rounding=ROUND_UP)
    if maximum <= 0:
        maximum = Decimal("0.000001")
    quote_id = str(uuid4())
    reserved_credits = int((maximum * CREDITS_PER_USD).to_integral_value(rounding=ROUND_UP))
    if reserved_credits <= 0:
        reserved_credits = 1
    # Reserve customer credits before contacting the provider. Store pricing
    # metadata only; prompts and generated text are never written to the ledger.
    reserve_credits(
        settings, user_id=user_id, quote_id=quote_id, idempotency_key=str(uuid4()),
        amount_credits=reserved_credits, price_version=CREDIT_PRICE_VERSION,
        operation_type="text_generation",
        operation_snapshot={
            "provider": "deepseek", "model": _normalized_model(settings.ai_model),
            "estimated_provider_cost_usd": str(maximum),
            "credit_conversion": "100_credits_per_usd",
        },
    )
    try:
        reserve_provider_spend(settings, "deepseek", quote_id, user_id, float(maximum))
    except Exception:
        # No provider call has started. Release the customer hold; if release
        # cannot be confirmed, it remains visible for reconciliation.
        try:
            finish_credit_reservation(settings, quote_id=quote_id, status="released",
                                      reason="provider_spend_reservation_failed_before_call")
        except Exception as release_error:
            logger.warning("Text credit hold release needs reconciliation: error_type=%s",
                           type(release_error).__name__)
        raise
    return {
        "quote_id": quote_id, "reserved_usd": maximum,
        "input_rate": input_rate, "output_rate": output_rate,
        "reserved_credits": reserved_credits,
    }


def settle_text_request(settings: Settings, reservation, result=None, failed: bool = False):
    if reservation is None:
        return
    if failed or result is None:
        finish_provider_spend(settings, reservation["quote_id"], "uncertain",
                              note="deepseek_request_failed_charge_status_unknown")
        return
    if result.input_tokens is None or result.output_tokens is None:
        finish_provider_spend(settings, reservation["quote_id"], "uncertain",
                              note="deepseek_usage_tokens_missing_reconciliation_required")
        return
    token_cost = ((Decimal(result.input_tokens) * reservation["input_rate"]) +
                   (Decimal(result.output_tokens) * reservation["output_rate"])) / USD_PER_MILLION
    # LiteLLM's reported cost is an additional signal, never a reason to lower
    # the conservative official-rate calculation.
    reported = getattr(result, "cost_usd", None)
    reported_cost = Decimal(str(reported)) if reported is not None else Decimal("0")
    actual = max(token_cost, reported_cost)
    actual = actual.quantize(Decimal("0.000001"), rounding=ROUND_UP)
    actual_credits = int((actual * CREDITS_PER_USD).to_integral_value(rounding=ROUND_UP))
    # Settle provider spend first. If credit settlement fails, the customer hold
    # remains reserved and the mismatch is visible for reconciliation.
    finish_provider_spend(settings, reservation["quote_id"], "settled",
                          actual_cost_usd=float(actual),
                          note="deepseek_actual_tokens_at_conservative_peak_cache_miss_rates")
    if actual_credits > reservation["reserved_credits"]:
        logger.error("Text usage exceeded reserved customer credits; hold retained for owner reconciliation")
        return
    settle_credit_reservation_actual(
        settings, quote_id=reservation["quote_id"], actual_credits=actual_credits,
        reason="deepseek_actual_token_cost_at_100_credits_per_usd",
    )
