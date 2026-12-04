"""Shared headers for privileged server-to-Supabase REST requests.

Legacy service_role keys are JWTs and need both headers. New sb_secret_* keys
are opaque API keys and must be sent only in apikey (never as Bearer tokens).
"""
from __future__ import annotations


def service_role_headers(
    api_key: str,
    *,
    prefer: str | None = "return=representation",
) -> dict[str, str]:
    key = api_key.strip()
    if not key:
        raise ValueError("A server-side Supabase key is required.")

    headers = {
        "apikey": key,
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer

    # Only JWT-shaped legacy service_role keys are valid Bearer credentials.
    if key.startswith("eyJ") and key.count(".") == 2:
        headers["Authorization"] = f"Bearer {key}"
    return headers
