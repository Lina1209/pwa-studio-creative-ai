import httpx
from datetime import datetime, timezone
from uuid import UUID
from fastapi import HTTPException

from app.core.config import Settings
from app.services.community_rate_limit import consume_community_rate_limit
from app.services.supabase_rest import service_role_headers


def _request(settings: Settings, method: str, table: str, *, params=None, payload=None, prefer="return=representation"):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Messaging storage is not configured.")
    headers = service_role_headers(settings.supabase_service_role_key, prefer=prefer)
    try:
        response = httpx.request(
            method, f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}",
            headers=headers, params=params, json=payload, timeout=12.0,
        )
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Messaging storage rejected the request.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Messaging storage is temporarily unavailable.") from exc


def _consume_message_rate_limit(settings: Settings, sender_id: str):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Messaging protection is not configured.")
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/consume_direct_message_rate_limit"
    try:
        response = httpx.post(
            url,
            json={"p_sender_id": sender_id, "p_window_seconds": 60, "p_max_messages": 20},
            headers=service_role_headers(settings.supabase_service_role_key, prefer=None),
            timeout=8.0,
        )
        response.raise_for_status()
        result = response.json()
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=503, detail="Messaging protection is temporarily unavailable.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Messaging protection is temporarily unavailable.") from exc

    if isinstance(result, list):
        result = result[0] if result else {}
    if not isinstance(result, dict) or result.get("allowed") is not True:
        retry_after = result.get("retry_after_seconds", 60) if isinstance(result, dict) else 60
        try:
            retry_after = max(1, min(3600, int(retry_after)))
        except (TypeError, ValueError):
            retry_after = 60
        raise HTTPException(
            status_code=429,
            detail="Вы отправили слишком много сообщений. Подождите немного.",
            headers={"Retry-After": str(retry_after)},
        )


def _canonical_pair(first: str, second: str):
    try:
        a, b = UUID(first), UUID(second)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="A valid account ID is required.") from exc
    if a == b:
        raise HTTPException(status_code=400, detail="You cannot start a conversation with yourself.")
    return tuple(sorted((str(a), str(b))))


def list_conversations(settings: Settings, user_id: str):
    return _request(settings, "GET", "conversation_threads", params={
        "select": "id,user_a_id,user_b_id,created_at,updated_at,last_message_at",
        "or": f"(user_a_id.eq.{user_id},user_b_id.eq.{user_id})",
        "order": "last_message_at.desc.nullslast,created_at.desc", "limit": "100",
    })


def _get_or_create_thread(settings: Settings, user_id: str, recipient_id: str):
    user_a, user_b = _canonical_pair(user_id, recipient_id)
    rows = _request(settings, "POST", "conversation_threads",
        params={"on_conflict": "user_a_id,user_b_id"},
        payload={"user_a_id": user_a, "user_b_id": user_b},
        prefer="resolution=ignore-duplicates,return=representation")
    if rows:
        return rows[0]
    rows = _request(settings, "GET", "conversation_threads", params={
        "select": "id,user_a_id,user_b_id,created_at,updated_at,last_message_at",
        "user_a_id": f"eq.{user_a}", "user_b_id": f"eq.{user_b}", "limit": "1",
    })
    if not rows:
        raise HTTPException(status_code=502, detail="Conversation could not be opened.")
    return rows[0]


def send_message(settings: Settings, sender_id: str, recipient_id: str, body: str):
    _canonical_pair(sender_id, recipient_id)
    if not body or not body.strip():
        raise HTTPException(status_code=422, detail="Message text cannot be empty.")
    blocked = _request(settings, "GET", "user_blocks", params={
        "select": "id",
        "or": f"(and(blocker_id.eq.{sender_id},blocked_id.eq.{recipient_id}),and(blocker_id.eq.{recipient_id},blocked_id.eq.{sender_id}))",
        "limit": "1",
    })
    if blocked:
        raise HTTPException(status_code=403, detail="Messaging is unavailable for this user pair.")
    # Atomic server-side admission closes the race in a read-then-insert counter.
    # A failed later insert consumes one slot conservatively for this short window.
    _consume_message_rate_limit(settings, sender_id)
    thread = _get_or_create_thread(settings, sender_id, recipient_id)
    rows = _request(settings, "POST", "direct_messages",
        params={"select": "id,thread_id,sender_id,recipient_id,body,read_at,created_at"},
        payload={"thread_id": thread["id"], "sender_id": sender_id,
                 "recipient_id": recipient_id, "body": body.strip(), "attachments": []})
    if not rows:
        raise HTTPException(status_code=502, detail="Message could not be sent.")
    message = rows[0]
    _request(settings, "PATCH", "conversation_threads",
        params={"id": f"eq.{thread['id']}"},
        payload={"last_message_at": message["created_at"], "updated_at": message["created_at"]})
    return message


def list_messages(settings: Settings, user_id: str, thread_id: str):
    try:
        thread_uuid = str(UUID(thread_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="A valid conversation ID is required.") from exc
    threads = _request(settings, "GET", "conversation_threads", params={
        "select": "id,user_a_id,user_b_id", "id": f"eq.{thread_uuid}",
        "or": f"(user_a_id.eq.{user_id},user_b_id.eq.{user_id})", "limit": "1",
    })
    if not threads:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return _request(settings, "GET", "direct_messages", params={
        "select": "id,thread_id,sender_id,recipient_id,body,read_at,created_at,edited_at",
        "thread_id": f"eq.{thread_uuid}",
        "or": f"(and(sender_id.eq.{user_id},deleted_for_sender_at.is.null),and(recipient_id.eq.{user_id},deleted_for_recipient_at.is.null))",
        "order": "created_at.asc", "limit": "200",
    })


def mark_conversation_read(settings: Settings, user_id: str, thread_id: str):
    try:
        thread_uuid = str(UUID(thread_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="A valid conversation ID is required.") from exc
    threads = _request(settings, "GET", "conversation_threads", params={
        "select": "id", "id": f"eq.{thread_uuid}",
        "or": f"(user_a_id.eq.{user_id},user_b_id.eq.{user_id})", "limit": "1",
    })
    if not threads:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    now = datetime.now(timezone.utc).isoformat()
    rows = _request(settings, "PATCH", "direct_messages", params={
        "thread_id": f"eq.{thread_uuid}", "recipient_id": f"eq.{user_id}",
        "read_at": "is.null", "select": "id",
    }, payload={"read_at": now})
    return {"updated": len(rows)}


def ensure_target_not_owner(settings: Settings, target_id: str):
    """Prevent moderation and community actions from targeting the configured studio owner."""
    try:
        target = str(UUID(target_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="A valid user ID is required.") from exc
    owner_id = (settings.owner_user_id or "").strip()
    if owner_id and target.lower() == owner_id.lower():
        raise HTTPException(status_code=403, detail="The studio owner account is protected.")

    owner_email = (settings.owner_email or "").strip().lower()
    if not owner_email:
        return
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Administrator protection is temporarily unavailable.")

    headers = service_role_headers(settings.supabase_service_role_key, prefer=None)
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/auth/v1/admin/users/{target}",
            headers=headers,
            timeout=12.0,
        )
        if response.status_code == 404:
            raise HTTPException(status_code=404, detail="User not found.")
        response.raise_for_status()
        data = response.json()
        account = data.get("user", data) if isinstance(data, dict) else {}
        email = account.get("email") if isinstance(account, dict) else None
        if isinstance(email, str) and email.strip().lower() == owner_email:
            raise HTTPException(status_code=403, detail="The studio owner account is protected.")
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Administrator protection is temporarily unavailable.") from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="Administrator protection is temporarily unavailable.") from exc

def block_user(settings: Settings, blocker_id: str, blocked_id: str):
    _canonical_pair(blocker_id, blocked_id)
    consume_community_rate_limit(settings, blocker_id, "block_action")
    rows = _request(settings, "POST", "user_blocks",
        params={"on_conflict": "blocker_id,blocked_id"},
        payload={"blocker_id": blocker_id, "blocked_id": blocked_id},
        prefer="resolution=ignore-duplicates,return=representation")
    return {"blocked": True, "created": bool(rows)}


def unblock_user(settings: Settings, blocker_id: str, blocked_id: str):
    _canonical_pair(blocker_id, blocked_id)
    consume_community_rate_limit(settings, blocker_id, "block_action")
    _request(settings, "DELETE", "user_blocks", params={
        "blocker_id": f"eq.{blocker_id}", "blocked_id": f"eq.{blocked_id}",
    }, prefer="return=minimal")
    return {"blocked": False}


def list_blocked_users(settings: Settings, blocker_id: str):
    return _request(settings, "GET", "user_blocks", params={
        "select": "blocked_id,created_at", "blocker_id": f"eq.{blocker_id}",
        "order": "created_at.desc", "limit": "200",
    })


def edit_message(settings: Settings, user_id: str, message_id: str, body: str):
    if not body or not body.strip():
        raise HTTPException(status_code=422, detail="Message text cannot be empty.")
    try:
        message_uuid = str(UUID(message_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="A valid message ID is required.") from exc
    rows = _request(settings, "PATCH", "direct_messages", params={
        "id": f"eq.{message_uuid}", "sender_id": f"eq.{user_id}",
        "select": "id,thread_id,sender_id,recipient_id,body,read_at,created_at,edited_at",
    }, payload={"body": body.strip(), "edited_at": datetime.now(timezone.utc).isoformat()})
    if not rows:
        raise HTTPException(status_code=404, detail="Message not found or not editable.")
    return rows[0]


def delete_message_for_self(settings: Settings, user_id: str, message_id: str):
    try:
        message_uuid = str(UUID(message_id))
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail="A valid message ID is required.") from exc
    # Determine which side of the conversation owns this message view.
    rows = _request(settings, "GET", "direct_messages", params={
        "select": "id,sender_id,recipient_id", "id": f"eq.{message_uuid}",
        "or": f"(sender_id.eq.{user_id},recipient_id.eq.{user_id})", "limit": "1",
    })
    if not rows:
        raise HTTPException(status_code=404, detail="Message not found.")
    column = "deleted_for_sender_at" if rows[0]["sender_id"] == user_id else "deleted_for_recipient_at"
    updated = _request(settings, "PATCH", "direct_messages", params={
        "id": f"eq.{message_uuid}",
        # Re-check participant ownership in the write itself. The service-role
        # client bypasses RLS, so the authorization predicate must be explicit.
        "or": f"(sender_id.eq.{user_id},recipient_id.eq.{user_id})",
        "select": "id",
    }, payload={column: datetime.now(timezone.utc).isoformat()})
    if not updated:
        raise HTTPException(status_code=404, detail="Message not found.")
    return {"deleted_for_you": True}

