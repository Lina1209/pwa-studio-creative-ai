"""Owner-scoped persistent conversation history for non-Kati assistants."""
from __future__ import annotations

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers

ASSISTANT_ID = "pixel"


def _uuid(value: str) -> str:
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=404, detail="Conversation not found.") from exc


def _request(settings: Settings, method: str, table: str, *, params=None, payload=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Assistant conversation storage is not configured.")
    headers = service_role_headers(settings.supabase_service_role_key, prefer="return=representation")
    try:
        response = httpx.request(
            method, f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}",
            headers=headers, params=params, json=payload, timeout=10.0,
        )
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise HTTPException(status_code=404, detail="Conversation not found.") from exc
        raise HTTPException(status_code=502, detail="Assistant conversation storage rejected the request.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Assistant conversation storage is temporarily unavailable.") from exc


def list_conversations(settings: Settings, user_id: str) -> list[dict]:
    return _request(settings, "GET", "assistant_conversations", params={
        "select": "id,title,created_at,updated_at", "user_id": f"eq.{user_id}",
        "assistant_id": f"eq.{ASSISTANT_ID}", "order": "updated_at.desc", "limit": "50",
    })


def create_conversation(settings: Settings, user_id: str, title: str = "Новый диалог Pixel") -> dict:
    rows = _request(settings, "POST", "assistant_conversations", payload={
        "user_id": user_id, "assistant_id": ASSISTANT_ID,
        "title": title.strip()[:100] or "Новый диалог Pixel",
    })
    if not rows:
        raise HTTPException(status_code=502, detail="Could not create the conversation.")
    return rows[0]


def _owned_conversation(settings: Settings, user_id: str, conversation_id: str) -> dict:
    cid = _uuid(conversation_id)
    rows = _request(settings, "GET", "assistant_conversations", params={
        "select": "id,title,assistant_id", "id": f"eq.{cid}",
        "user_id": f"eq.{user_id}", "assistant_id": f"eq.{ASSISTANT_ID}", "limit": "1",
    })
    if not rows:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return rows[0]


def list_messages(settings: Settings, user_id: str, conversation_id: str) -> list[dict]:
    _owned_conversation(settings, user_id, conversation_id)
    rows = _request(settings, "GET", "assistant_messages", params={
        "select": "id,role,content,created_at", "conversation_id": f"eq.{_uuid(conversation_id)}",
        "user_id": f"eq.{user_id}", "order": "created_at.desc", "limit": "50",
    })
    return list(reversed(rows))


def append_exchange(settings: Settings, user_id: str, conversation_id: str,
                    user_message: str, assistant_message: str) -> dict:
    conversation = _owned_conversation(settings, user_id, conversation_id)
    rows = _request(settings, "POST", "assistant_messages", payload=[
        {"conversation_id": conversation["id"], "user_id": user_id,
         "role": "user", "content": user_message},
        {"conversation_id": conversation["id"], "user_id": user_id,
         "role": "assistant", "content": assistant_message},
    ])
    if not rows or len(rows) != 2:
        raise HTTPException(status_code=502, detail="Could not save the complete assistant exchange.")
    if conversation["title"] == "Новый диалог Pixel":
        title = " ".join(user_message.split())[:80] or "Новый диалог Pixel"
        _request(settings, "PATCH", "assistant_conversations", params={
            "id": f"eq.{conversation['id']}", "user_id": f"eq.{user_id}",
            "assistant_id": f"eq.{ASSISTANT_ID}",
        }, payload={"title": title})
    return {"conversation_id": conversation["id"]}


def rename_conversation(settings: Settings, user_id: str, conversation_id: str, title: str) -> dict:
    _owned_conversation(settings, user_id, conversation_id)
    rows = _request(settings, "PATCH", "assistant_conversations", params={
        "id": f"eq.{_uuid(conversation_id)}", "user_id": f"eq.{user_id}",
        "assistant_id": f"eq.{ASSISTANT_ID}", "select": "id,title,updated_at",
    }, payload={"title": title.strip()[:100] or "Новый диалог Pixel"})
    if not rows:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return rows[0]


def delete_conversation(settings: Settings, user_id: str, conversation_id: str) -> dict:
    _owned_conversation(settings, user_id, conversation_id)
    rows = _request(settings, "DELETE", "assistant_conversations", params={
        "id": f"eq.{_uuid(conversation_id)}", "user_id": f"eq.{user_id}",
        "assistant_id": f"eq.{ASSISTANT_ID}", "select": "id",
    })
    return {"deleted": bool(rows)}
