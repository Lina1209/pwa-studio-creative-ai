from __future__ import annotations

from app.core.config import Settings
from app.services.financial_controls_service import get_controls


def _has_complete_price_schedule(settings: Settings, provider: str) -> bool:
    if provider == "deepseek":
        # DeepSeek pricing is maintained as a versioned server-side schedule.
        from app.services.token_budget_service import _text_price_schedule
        return _text_price_schedule(settings, provider) is not None
    if provider == "gemini":
        fields = (
            settings.gemini_text_priced_model,
            settings.gemini_text_input_rate_usd_per_million,
            settings.gemini_text_output_rate_usd_per_million,
            settings.gemini_text_price_version,
        )
    elif provider == "anthropic":
        fields = (
            settings.anthropic_text_priced_model,
            settings.anthropic_text_input_rate_usd_per_million,
            settings.anthropic_text_output_rate_usd_per_million,
            settings.anthropic_text_price_version,
        )
    else:
        return False
    if any(value is None or not str(value).strip() for value in fields):
        return False
    try:
        from decimal import Decimal, InvalidOperation
        rates = (
            Decimal(str(fields[1]).strip()),
            Decimal(str(fields[2]).strip()),
        )
    except (InvalidOperation, ValueError):
        return False
    return all(rate.is_finite() and rate > 0 for rate in rates) and (
        settings.ai_model.strip().lower().split("/")[-1]
        == str(fields[0]).strip().lower().split("/")[-1]
    )


def build_provider_catalog(settings: Settings) -> dict:
    """Return owner-safe provider metadata. Never return credentials or raw secrets."""
    controls = get_controls(settings)
    selected = settings.ai_provider.strip().lower()
    selected = "anthropic" if selected == "claude" else selected
    configured = {
        "openai": bool(settings.openai_api_key),
        "deepseek": bool(settings.deepseek_api_key),
        "anthropic": bool(settings.anthropic_api_key),
        "gemini": bool(settings.gemini_api_key),
        "ollama": bool(settings.ollama_api_base),
    }
    models = {
        "openai": settings.ai_model if selected == "openai" else None,
        "deepseek": settings.ai_model if selected == "deepseek" else None,
        "anthropic": settings.ai_model if selected == "anthropic" else None,
        "gemini": settings.ai_model if selected == "gemini" else None,
        "ollama": settings.ai_model if selected == "ollama" else None,
    }
    rows = []
    for provider in ("deepseek", "gemini", "anthropic", "openai", "ollama"):
        local = provider == "ollama"
        price_ready = local or _has_complete_price_schedule(settings, provider)
        enabled = local or controls["provider_enabled"].get(provider, False) is True
        rows.append({
            "provider": provider,
            "configured": configured[provider],
            "selected": selected == provider,
            "enabled_by_owner": enabled,
            "pricing_ready": price_ready,
            "ready_for_request": (
                configured[provider] and enabled and price_ready
                and (local or controls.get("paid_generation_enabled") is True)
            ),
            "model": models[provider],
            "billing": "local" if local else "paid",
        })
    return {
        "selected_provider": selected,
        "paid_generation_enabled": controls.get("paid_generation_enabled") is True,
        "providers": rows,
        "routing_mode": "manual",
        "automatic_fallback_enabled": False,
        "provider_health_checks_enabled": False,
        "secrets_exposed": False,
    }
