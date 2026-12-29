"""Shared headers for privileged server-to-Supabase REST requests.

Legacy service_role keys are JWTs and need both headers. New sb_secret_*
keys are opaque API keys and must be sent only in apikey, never as Bearer.
"""
from __future__ import annotations


def service_role_headers(
    api_key: str,
    *,
    prefer: str | None = "return=representation",
) -> dict[str, str]:
    if not isinstance(api_key, str):
        raise ValueError("A server-side Supabase key is required.")
    key = api_key.strip()
    # Dashboard pastes can include a Bearer prefix or wrapped lines. Neither
    # belongs in the actual key value and either can break HTTP header framing.
    if key[:7].lower() == "bearer ":
        key = key[7:].strip()
    key = "".join(key.split())
    if not key:
        raise ValueError("A server-side Supabase key is required.")
    if any(ord(char) < 33 or ord(char) > 126 for char in key):
        raise ValueError("The server-side Supabase key contains invalid header characters.")

    headers = {
        "apikey": key,
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer

    if key.startswith("eyJ") and key.count(".") == 2:
        headers["Authorization"] = f"Bearer {key}"
    return headers
