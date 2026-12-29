import logging
import time
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers
from app.services.rate_limit_service import consume_community_rate_limit

logger = logging.getLogger(__name__)


def _request(settings: Settings, method: str, table: str, *, params=None, payload=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Moderation storage is not configured.")
    base = settings.supabase_url.rstrip("/")
    headers = service_role_headers(settings.supabase_service_role_key)
    # The suspension lookup is a read-only GET on every authenticated AI request.
    # Retry transient transport failures only for GET: never replay moderation writes.
    attempts = 3 if method.upper() == "GET" else 1
    for attempt in range(attempts):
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
            # Do not return upstream details or credentials to the client.
            raise HTTPException(status_code=502, detail="Moderation storage rejected the request.") from exc
        except httpx.TransportError as exc:
            if attempt + 1 < attempts:
                logger.warning(
                    "Moderation storage GET transport failure; retrying: table=%s attempt=%s error_type=%s",
                    table, attempt + 1, type(exc).__name__,
                )
                time.sleep(0.25 * (attempt + 1))
                continue
            logger.error(
                "Moderation storage unavailable: method=%s table=%s attempts=%s error_type=%s",
                method.upper(), table, attempts, type(exc).__name__,
            )
            raise HTTPException(status_code=503, detail="Moderation storage is temporarily unavailable.") from exc
        except httpx.HTTPError as exc:
            logger.error(
                "Moderation storage request failed: method=%s table=%s error_type=%s",
                method.upper(), table, type(exc).__name__,
            )
            raise HTTPException(status_code=503, detail="Moderation storage is temporarily unavailable.") from exc



def create_user_report(settings: Settings, reporter_user_id: str, payload):
    consume_community_rate_limit(settings, reporter_user_id, "report_submission")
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
    rows = _request(settings, "PATCH", "user_reports",
        params={"id": f"eq.{report_id}", "select": "id,status,created_at,reporter_user_id"},
        payload={"status": payload.status, "moderator_note": payload.moderator_note,
                 "reviewed_by": moderator_id, "reviewed_at": datetime.now(timezone.utc).isoformat()})
    if not rows:
        raise HTTPException(status_code=404, detail="Report not found.")
    _write_audit(settings, moderator_id, "report.reviewed", "report", report_id,
                 {"status": payload.status})
    return rows[0]


def create_suspension(settings: Settings, moderator_id: str, payload):
    rows = _request(settings, "POST", "user_suspensions",
        params={"select": "id,user_id,reason,scope,expires_at,created_at"},
        payload={"user_id": payload.user_id, "reason": payload.reason,
                 "scope": payload.scope, "created_by": moderator_id,
                 "expires_at": payload.expires_at})
    if not rows:
        raise HTTPException(status_code=502, detail="The restriction could not be created.")
    row = rows[0]
    _write_audit(settings, moderator_id, "user.suspended", "suspension", row["id"],
                 {"user_id": payload.user_id, "scope": payload.scope})
    return row


def list_suspensions(settings: Settings):
    return _request(settings, "GET", "user_suspensions",
        params={"select": "id,user_id,reason,scope,created_by,expires_at,revoked_at,created_at",
                "order": "created_at.desc", "limit": "100"})


def revoke_suspension(settings: Settings, moderator_id: str, suspension_id: str):
    rows = _request(settings, "PATCH", "user_suspensions",
        params={"id": f"eq.{suspension_id}", "revoked_at": "is.null",
                "select": "id,user_id,scope"},
        payload={"revoked_at": datetime.now(timezone.utc).isoformat(), "revoked_by": moderator_id})
    if not rows:
        raise HTTPException(status_code=404, detail="Active restriction not found.")
    _write_audit(settings, moderator_id, "user.suspension_revoked", "suspension", suspension_id,
                 {"user_id": rows[0]["user_id"], "scope": rows[0]["scope"]})
    return {"success": True, "id": suspension_id}


def _write_audit(settings: Settings, actor_id: str, action: str, entity_type: str,
                 entity_id: str, metadata: dict):
    _request(settings, "POST", "admin_audit_log",
        payload={"actor_user_id": actor_id, "action": action,
                 "entity_type": entity_type, "entity_id": entity_id,
                 "metadata": metadata})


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
