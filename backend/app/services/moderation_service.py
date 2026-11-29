import httpx
from datetime import datetime, timezone
from fastapi import HTTPException

from app.core.config import Settings
from app.services.community_rate_limit import consume_community_rate_limit
from app.services.report_duplicate_guard import guard_duplicate_report
from app.services.supabase_rest import service_role_headers


def _request(settings: Settings, method: str, table: str, *, params=None, payload=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Moderation storage is not configured.")
    base = settings.supabase_url.rstrip("/")
    headers = service_role_headers(settings.supabase_service_role_key)
    try:
        response = httpx.request(
            method,
            f"{base}/rest/v1/{table}",
            headers=headers,
            params=params,
            json=payload,
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Moderation storage rejected the request.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Moderation storage is temporarily unavailable.") from exc


def _rpc(settings: Settings, function_name: str, payload: dict):
    """Execute a mutation and its immutable audit insert in one database transaction."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Moderation storage is not configured.")
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/{function_name}"
    try:
        response = httpx.post(
            url,
            headers=service_role_headers(settings.supabase_service_role_key, prefer=None),
            json=payload,
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json() if response.content else None
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Moderation storage rejected the request.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Moderation storage is temporarily unavailable.") from exc


def create_user_report(settings: Settings, reporter_user_id: str, payload):
    consume_community_rate_limit(settings, reporter_user_id, "report_create")
    guard_duplicate_report(settings, reporter_user_id, payload)
    rows = _request(
        settings,
        "POST",
        "user_reports",
        params={"select": "id,status,created_at"},
        payload={
            "reporter_user_id": reporter_user_id,
            "reported_user_id": payload.reported_user_id,
            "category": payload.category,
            "description": payload.description,
            "content_reference": payload.content_reference,
        },
    )
    if not rows:
        raise HTTPException(status_code=502, detail="The report could not be saved.")
    return rows[0]


def list_user_reports(settings: Settings):
    return _request(
        settings,
        "GET",
        "user_reports",
        params={
            "select": "id,reporter_user_id,reported_user_id,category,description,content_reference,status,moderator_note,created_at",
            "order": "created_at.desc",
            "limit": "100",
        },
    )


def review_user_report(settings: Settings, report_id: str, moderator_id: str, payload):
    row = _rpc(settings, "moderation_review_report", {
        "p_report_id": report_id,
        "p_moderator_id": moderator_id,
        "p_status": payload.status,
        "p_moderator_note": payload.moderator_note,
    })
    if not row:
        raise HTTPException(status_code=404, detail="Report not found.")
    return row


def create_suspension(settings: Settings, moderator_id: str, payload):
    row = _rpc(settings, "moderation_create_suspension", {
        "p_user_id": payload.user_id,
        "p_moderator_id": moderator_id,
        "p_reason": payload.reason,
        "p_scope": payload.scope,
        "p_expires_at": payload.expires_at,
    })
    if not row:
        raise HTTPException(status_code=502, detail="The restriction could not be created.")
    return row


def list_suspensions(settings: Settings):
    return _request(settings, "GET", "user_suspensions",
        params={"select": "id,user_id,reason,scope,created_by,expires_at,revoked_at,created_at",
                "order": "created_at.desc", "limit": "100"})


def revoke_suspension(settings: Settings, moderator_id: str, suspension_id: str):
    row = _rpc(settings, "moderation_revoke_suspension", {
        "p_suspension_id": suspension_id,
        "p_moderator_id": moderator_id,
    })
    if not row:
        raise HTTPException(status_code=404, detail="Active restriction not found.")
    return {"success": True, "id": suspension_id}


def ensure_user_not_suspended(settings: Settings, user_id: str, scope: str):
    now = datetime.now(timezone.utc).isoformat()
    rows = _request(settings, "GET", "user_suspensions",
        params={"select": "id,reason,expires_at",
                "user_id": f"eq.{user_id}",
                "scope": f"in.(platform,{scope})",
                "revoked_at": "is.null",
                "or": f"(expires_at.is.null,expires_at.gt.{now})",
                "limit": "1"})
    if rows:
        raise HTTPException(status_code=403, detail="This account is temporarily restricted from using this feature.")
