"""Server-side, owner-scoped CRUD for explicitly enabled assistant memories."""
from __future__ import annotations

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers

ASSISTANT_SPACES = {"kati", "pixel", "finance_auditor"}
MEMORY_CATEGORIES = {"project", "workflow", "preference", "other"}


def _space(value: str) -> str:
    if value not in ASSISTANT_SPACES:
        raise HTTPException(status_code=404, detail="Unknown assistant memory space.")
    return value


def _user_id(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=401, detail="A verified account identity is required.") from exc


def _request(settings: Settings, method: str, table: str, *, params=None, payload=None, prefer="return=representation"):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Assistant memory storage is not configured.")
    headers = service_role_headers(settings.supabase_service_role_key, prefer=prefer)
    try:
        response = httpx.request(
            method,
            f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}",
            headers=headers,
            params=params,
            json=payload,
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        # Never expose provider response bodies, SQL, or storage credentials.
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Memory item not found.") from exc
        if exc.response.status_code in (400, 409, 422):
            raise HTTPException(status_code=422, detail="Memory change violates a validation or quota limit.") from exc
        raise HTTPException(status_code=502, detail="Assistant memory storage rejected the request.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Assistant memory storage is temporarily unavailable.") from exc


def get_memory_bundle(settings: Settings, user_id: str, assistant_id: str) -> dict:
    uid, space = _user_id(user_id), _space(assistant_id)
    settings_rows = _request(settings, "GET", "assistant_memory_settings", params={
        "select": "enabled,updated_at", "user_id": f"eq.{uid}",
        "assistant_id": f"eq.{space}", "limit": "1",
    })
    enabled = bool(settings_rows and settings_rows[0].get("enabled") is True)
    # The management API can still display and delete saved notes while consent is off.
    # Chat retrieval is separately gated in list_enabled_memory_notes below.
    notes = _request(settings, "GET", "assistant_memories", params={
        "select": "id,assistant_id,category,content,created_at,updated_at",
        "user_id": f"eq.{uid}", "assistant_id": f"eq.{space}",
        "order": "updated_at.desc", "limit": "30",
    })
    return {"assistant_id": space, "enabled": enabled, "notes": notes}


def set_memory_consent(settings: Settings, user_id: str, assistant_id: str, enabled: bool) -> dict:
    uid, space = _user_id(user_id), _space(assistant_id)
    rows = _request(settings, "POST", "assistant_memory_settings", payload={
        "user_id": uid, "assistant_id": space, "enabled": enabled,
    }, prefer="resolution=merge-duplicates,return=representation")
    return {"assistant_id": space, "enabled": bool(rows and rows[0].get("enabled") is True)}


def create_memory_note(settings: Settings, user_id: str, assistant_id: str, category: str, content: str) -> dict:
    uid, space = _user_id(user_id), _space(assistant_id)
    _require_enabled(settings, uid, space)
    rows = _request(settings, "POST", "assistant_memories", payload={
        "user_id": uid, "assistant_id": space, "category": category, "content": content.strip(),
    })
    if not rows:
        raise HTTPException(status_code=502, detail="Could not save the memory note.")
    return rows[0]


def update_memory_note(settings: Settings, user_id: str, assistant_id: str, note_id: str, category: str, content: str) -> dict:
    uid, space = _user_id(user_id), _space(assistant_id)
    _require_enabled(settings, uid, space)
    try:
        note_uuid = str(UUID(note_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Memory item not found.") from exc
    rows = _request(settings, "PATCH", "assistant_memories", params={
        "id": f"eq.{note_uuid}", "user_id": f"eq.{uid}", "assistant_id": f"eq.{space}",
        "select": "id,assistant_id,category,content,created_at,updated_at",
    }, payload={"category": category, "content": content.strip()})
    if not rows:
        raise HTTPException(status_code=404, detail="Memory item not found.")
    return rows[0]


def delete_memory_note(settings: Settings, user_id: str, assistant_id: str, note_id: str) -> dict:
    uid, space = _user_id(user_id), _space(assistant_id)
    try:
        note_uuid = str(UUID(note_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=404, detail="Memory item not found.") from exc
    rows = _request(settings, "DELETE", "assistant_memories", params={
        "id": f"eq.{note_uuid}", "user_id": f"eq.{uid}", "assistant_id": f"eq.{space}",
        "select": "id",
    })
    if not rows:
        raise HTTPException(status_code=404, detail="Memory item not found.")
    return {"deleted": True}


def delete_all_memory(settings: Settings, user_id: str, assistant_id: str) -> dict:
    uid, space = _user_id(user_id), _space(assistant_id)
    rows = _request(settings, "DELETE", "assistant_memories", params={
        "user_id": f"eq.{uid}", "assistant_id": f"eq.{space}", "select": "id",
    })
    return {"deleted": len(rows)}


def _require_enabled(settings: Settings, user_id: str, assistant_id: str) -> None:
    rows = _request(settings, "GET", "assistant_memory_settings", params={
        "select": "enabled", "user_id": f"eq.{user_id}",
        "assistant_id": f"eq.{assistant_id}", "limit": "1",
    })
    if not rows or rows[0].get("enabled") is not True:
        raise HTTPException(status_code=409, detail="Enable this assistant's memory before saving or editing notes.")


def list_enabled_memory_notes(settings: Settings, user_id: str, assistant_id: str) -> list[dict[str, str]]:
    bundle = get_memory_bundle(settings, user_id, assistant_id)
    if not bundle["enabled"]:
        return []
    return [{"category": row["category"], "content": row["content"]} for row in bundle["notes"]]
