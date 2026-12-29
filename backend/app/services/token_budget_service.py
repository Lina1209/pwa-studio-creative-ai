from __future__ import annotations
from decimal import Decimal, InvalidOperation, ROUND_UP
from uuid import UUID, uuid4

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


def _configured_rate(value: str | None) -> Decimal | None:
    if value is None or not value.strip():
        return None
    try:
        rate = Decimal(value.strip())
    except (InvalidOperation, ValueError):
        return None
    return rate if rate.is_finite() and rate > 0 else None


def _text_price_schedule(settings: Settings, provider: str):
    if provider == "deepseek":
        model = _normalized_model(settings.ai_model)
        rates = DEEPSEEK_RATES.get(model)
        return (model, rates[0], rates[1], "deepseek-official-peak-v1") if rates else None

    if provider == "gemini":
        configured_model = settings.gemini_text_priced_model
        input_rate = _configured_rate(settings.gemini_text_input_rate_usd_per_million)
        output_rate = _configured_rate(settings.gemini_text_output_rate_usd_per_million)
        version = (settings.gemini_text_price_version or "").strip()
    elif provider in {"anthropic", "claude"}:
        configured_model = settings.anthropic_text_priced_model
        input_rate = _configured_rate(settings.anthropic_text_input_rate_usd_per_million)
        output_rate = _configured_rate(settings.anthropic_text_output_rate_usd_per_million)
        version = (settings.anthropic_text_price_version or "").strip()
    else:
        return None

    if not configured_model or not version or input_rate is None or output_rate is None:
        return None
    configured_model = _normalized_model(configured_model)
    selected_model = _normalized_model(settings.ai_model)
    if configured_model != selected_model:
        return None
    return configured_model, input_rate, output_rate, version


def _is_configured_owner(settings: Settings, user_id: str) -> bool:
    """Match only the immutable, canonical Supabase owner UUID; never trust email or role text."""
    configured_owner_id = (settings.owner_user_id or "").strip()
    try:
        return (
            str(UUID(configured_owner_id)) == configured_owner_id
            and str(UUID(user_id)) == user_id
            and configured_owner_id == user_id
        )
    except (TypeError, ValueError, AttributeError):
        return False


def reserve_text_request(settings: Settings, user_id: str, messages: list[dict[str, str]], provider: str | None = None):
    provider = (provider or settings.ai_provider).strip().lower()
    if provider == "ollama":
        # Local Ollama has no external provider spend.
        return None

    schedule = _text_price_schedule(settings, provider)
    if schedule is None:
        raise HTTPException(
            status_code=503,
            detail="Для выбранной текстовой модели нет полного подтверждённого тарифа. Запрос остановлен для защиты бюджета.",
        )
    model_name, input_rate, output_rate, price_version = schedule

    try:
        counter_model = settings.ai_model
        if provider == "gemini" and not counter_model.startswith("gemini/"):
            counter_model = f"gemini/{counter_model}"
        elif provider in {"anthropic", "claude"} and not counter_model.startswith("anthropic/"):
            counter_model = f"anthropic/{counter_model}"
        input_tokens = token_counter(model=counter_model, messages=messages)
        if not isinstance(input_tokens, int) or input_tokens < 0:
            raise ValueError("invalid_token_count")
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Не удалось безопасно оценить размер запроса. Обращение к AI остановлено.",
        ) from exc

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
    owner_credit_exempt = _is_configured_owner(settings, user_id)
    if not owner_credit_exempt:
        reserve_credits(
            settings, user_id=user_id, quote_id=quote_id, idempotency_key=str(uuid4()),
            amount_credits=reserved_credits, price_version=CREDIT_PRICE_VERSION,
            operation_type="text_generation",
            operation_snapshot={
                "provider": provider, "model": model_name,
                "provider_price_version": price_version,
                "input_rate_usd_per_million": str(input_rate),
                "output_rate_usd_per_million": str(output_rate),
                "estimated_provider_cost_usd": str(maximum),
                "credit_conversion": "100_credits_per_usd",
            },
        )
    try:
        # Provider spend is always reserved, including for the owner. This is the
        # real-cost guardrail and is deliberately not bypassed by owner exemption.
        reserve_provider_spend(settings, "anthropic" if provider == "claude" else provider,
                               quote_id, user_id, float(maximum))
    except Exception:
        if not owner_credit_exempt:
            try:
                finish_credit_reservation(
                    settings, quote_id=quote_id, status="released",
                    reason="provider_spend_reservation_failed_before_call",
                )
            except Exception as release_error:
                logger.warning(
                    "Text credit hold release needs reconciliation: error_type=%s",
                    type(release_error).__name__,
                )
        raise

    return {
        "quote_id": quote_id, "provider": "anthropic" if provider == "claude" else provider,
        "model": model_name, "price_version": price_version,
        "reserved_usd": maximum, "input_rate": input_rate,
        "output_rate": output_rate,
        "reserved_credits": 0 if owner_credit_exempt else reserved_credits,
        "owner_credit_exempt": owner_credit_exempt,
    }


def settle_text_request(settings: Settings, reservation, result=None, failed: bool = False):
    if reservation is None:
        return
    provider = reservation.get("provider", "deepseek")
    if failed or result is None:
        finish_provider_spend(
            settings, reservation["quote_id"], "uncertain",
            note=f"{provider}_request_failed_charge_status_unknown",
        )
        return
    if result.input_tokens is None or result.output_tokens is None:
        finish_provider_spend(
            settings, reservation["quote_id"], "uncertain",
            note=f"{provider}_usage_tokens_missing_reconciliation_required",
        )
        return

    token_cost = ((Decimal(result.input_tokens) * reservation["input_rate"]) +
                  (Decimal(result.output_tokens) * reservation["output_rate"])) / USD_PER_MILLION
    reported = getattr(result, "cost_usd", None)
    reported_cost = Decimal(str(reported)) if reported is not None else Decimal("0")
    actual = max(token_cost, reported_cost)
    actual = actual.quantize(Decimal("0.000001"), rounding=ROUND_UP)
    actual_credits = int((actual * CREDITS_PER_USD).to_integral_value(rounding=ROUND_UP))

    finish_provider_spend(
        settings, reservation["quote_id"], "settled",
        actual_cost_usd=float(actual),
        note=f"{provider}_actual_tokens_at_configured_verified_price_schedule",
    )
    if reservation.get("owner_credit_exempt") is True:
        return
    if actual_credits > reservation["reserved_credits"]:
        logger.error("Text usage exceeded reserved customer credits; hold retained for owner reconciliation")
        return
    settle_credit_reservation_actual(
        settings, quote_id=reservation["quote_id"], actual_credits=actual_credits,
        reason=f"{provider}_actual_token_cost_at_100_credits_per_usd",
    )
