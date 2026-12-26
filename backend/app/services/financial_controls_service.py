from __future__ import annotations
import httpx
from fastapi import HTTPException
from app.core.config import Settings
from app.services.supabase_rest import service_role_headers

PROVIDERS = {"deepseek", "openai", "anthropic", "gemini", "kling", "google_speech"}

def _request(settings: Settings, method: str, path: str, *, params=None, payload=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Financial controls storage is not configured.")
    try:
        response = httpx.request(method, f"{settings.supabase_url.rstrip('/')}/rest/v1/{path}",
            headers=service_role_headers(settings.supabase_service_role_key), params=params,
            json=payload, timeout=8.0)
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=503, detail="Financial controls are unavailable. Paid AI operations are paused.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Financial controls could not be checked. Paid AI operations are paused.") from exc

def get_controls(settings: Settings):
    rows = _request(settings, "GET", "studio_financial_controls",
        params={"select":"paid_generation_enabled,provider_enabled,updated_at,updated_by","id":"eq.true","limit":"1"})
    if not rows:
        raise HTTPException(status_code=503, detail="Financial controls are not initialized. Paid AI operations are paused.")
    row = rows[0]
    switches = row.get("provider_enabled")
    if not isinstance(switches, dict) or any(type(v) is not bool for v in switches.values()):
        raise HTTPException(status_code=503, detail="Financial controls are invalid. Paid AI operations are paused.")
    return row

def require_paid_operation(settings: Settings, provider: str):
    provider = provider.strip().lower()
    if provider == "ollama":
        return  # Local model; no external provider spend.
    if provider == "cloudflare":
        # Cloudflare is deliberately outside paid-provider switches only when the
        # owner explicitly attests that this account is on Workers Free. Cloudflare
        # enforces its 10,000-Neuron daily cap; requests fail when that cap is hit.
        if not (settings.cloudflare_workers_ai_enabled
                and settings.cloudflare_workers_ai_free_tier_confirmed
                and settings.cloudflare_account_id
                and settings.cloudflare_api_token):
            raise HTTPException(
                status_code=503,
                detail="Бесплатный Cloudflare AI не включён или не подтверждён владельцем.",
            )
        return
    row = get_controls(settings)
    if row.get("paid_generation_enabled") is not True or row["provider_enabled"].get(provider, False) is not True:
        raise HTTPException(status_code=503, detail="Платные AI-операции временно приостановлены владельцем студии.")

def update_controls(settings: Settings, actor_id: str, payload: dict):
    allowed = {"paid_generation_enabled", "provider_enabled"}
    if not payload or set(payload) - allowed:
        raise HTTPException(status_code=422, detail="Only supported financial switches can be changed.")
    enabled = payload.get("paid_generation_enabled")
    providers = payload.get("provider_enabled")
    if enabled is not None and type(enabled) is not bool:
        raise HTTPException(status_code=422, detail="paid_generation_enabled must be boolean.")
    if providers is not None and (not isinstance(providers, dict) or not providers
        or set(providers) - PROVIDERS or any(type(v) is not bool for v in providers.values())):
        raise HTTPException(status_code=422, detail="provider_enabled must contain supported provider boolean switches.")
    rows = _request(settings, "POST", "rpc/set_studio_financial_controls",
        payload={"p_actor_user_id":actor_id, "p_paid_generation_enabled":enabled,
                 "p_provider_enabled":providers})
    if not rows:
        raise HTTPException(status_code=503, detail="Financial controls update was not confirmed.")
    return rows[0]
