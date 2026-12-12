"""Minimal owner-only directory over community profiles; never reads auth.users."""
from __future__ import annotations

import re

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


_SEARCH_RE = re.compile(r"^[a-z0-9а-яё_. -]+$", re.IGNORECASE)


def list_owner_user_profiles(
    settings: Settings, *, query: str | None = None, limit: int = 30, offset: int = 0
) -> dict:
    """Return only explicitly public/listed profile fields, with bounded pagination."""
    if limit < 1 or limit > 100 or offset < 0 or offset > 10000:
        raise HTTPException(status_code=422, detail="Invalid user directory pagination.")

    params: dict[str, str] = {
        "select": "user_id,username,display_name,visibility,show_in_directory,created_at",
        # The owner directory is a convenience view of profiles users chose to publish.
        # Private or unlisted profiles must remain undiscoverable here too.
        "visibility": "eq.public",
        "show_in_directory": "eq.true",
        "order": "created_at.desc,user_id.asc",
        "limit": str(limit + 1),
        "offset": str(offset),
    }
    term = (query or "").strip().lower()
    if term:
        if len(term) < 2 or len(term) > 40 or not _SEARCH_RE.fullmatch(term):
            raise HTTPException(status_code=422, detail="Search must contain 2–40 supported characters.")
        # Characters that could alter PostgREST's filter grammar are rejected above.
        params["or"] = f"(username.ilike.*{term}*,display_name.ilike.*{term}*)"

    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="User directory storage is not configured.")

    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/user_profiles",
            headers=service_role_headers(settings.supabase_service_role_key),
            params=params,
            timeout=10.0,
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise HTTPException(status_code=502, detail="User directory returned an invalid response.")
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="User directory storage rejected the request.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="User directory storage is temporarily unavailable.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="User directory returned invalid data.") from exc

    has_more = len(rows) > limit
    items = rows[:limit]
    return {"items": items, "limit": limit, "offset": offset, "has_more": has_more}