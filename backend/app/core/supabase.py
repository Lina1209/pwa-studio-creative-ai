"""Shared helpers for server-only Supabase REST requests.

Legacy service_role JWTs are accepted as both the apikey and bearer token.
New sb_secret_* API keys are API keys, not JWTs, so they are sent only
through the apikey header and must never be wrapped in a Bearer token.
"""
from app.core.config import Settings


def service_role_headers(
    settings: Settings,
    *,
    prefer: str = "return=representation",
    include_content_type: bool = True,
) -> dict[str, str]:
    key = settings.supabase_service_role_key
    if not key:
        raise ValueError("Server-side Supabase credentials are not configured.")

    headers = {"apikey": key, "Prefer": prefer}
    if include_content_type:
        headers["Content-Type"] = "application/json"

    # Legacy service_role keys are JWTs. New sb_secret_* keys are opaque
    # API keys and must not be sent as Authorization bearer credentials.
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"

    return headers
