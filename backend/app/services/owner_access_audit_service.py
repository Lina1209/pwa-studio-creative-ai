"""Fail-closed append-only audit writes for private owner workspace reads."""
from __future__ import annotations

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers

ALLOWED_ACTIONS = {
    "owner.workspace.read",
    "owner.finance.read",
    "owner.finance.execute",
    "owner.finance.accountant.chat",
    "owner.finance.memory.manage",
    "owner.moderation.read",
    "owner.moderation.manage",
    "owner.users.read",
}
ALLOWED_RESOURCES = {
    "workspace_summary",
    "workspace_activity",
    "workspace_health",
    "finance_summary",
    "finance_controls",
    "provider_budgets",
    "provider_spend",
    "financial_reconciliation",
    "credit_expiry",
    "credit_refund",
    "provider_budget",
    "finance_report",
    "finance_recommendation",
    "accountant_chat",
    "accountant_memory",
    "moderation_reports",
    "moderation_suspensions",
    "owner_user_directory",
}


def audit_owner_access(settings: Settings, actor_user_id: str, action: str, resource: str) -> None:
    """Persist the access event before returning protected data; fail closed on any error."""
    try:
        actor_id = str(UUID(actor_user_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=403, detail="Owner identity could not be verified.") from exc

    if action not in ALLOWED_ACTIONS or resource not in ALLOWED_RESOURCES:
        raise HTTPException(status_code=400, detail="Invalid owner audit event.")

    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Owner access audit is unavailable.")

    try:
        response = httpx.post(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/admin_audit_log",
            headers=service_role_headers(settings.supabase_service_role_key),
            params={"select": "id"},
            json={
                "actor_user_id": actor_id,
                "action": action,
                "entity_type": "owner_workspace",
                "entity_id": resource,
                "metadata": {"source": "owner_workspace_api", "resource": resource},
            },
            timeout=5.0,
        )
        response.raise_for_status()
        rows = response.json() if response.content else []
        if not isinstance(rows, list) or not rows:
            raise HTTPException(status_code=503, detail="Owner access audit could not be confirmed.")
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Owner access audit is temporarily unavailable.") from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="Owner access audit response was invalid.") from exc
