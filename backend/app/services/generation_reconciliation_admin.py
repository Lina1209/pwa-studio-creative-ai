"""Owner-only read model for billable generation reconciliation."""
from __future__ import annotations

from fastapi import HTTPException

from app.core.config import Settings
from app.services.music_service import _rest


def list_generation_reconciliation(settings: Settings, limit: int = 100) -> list[dict]:
    """Return only jobs that need operator attention, without prompts or raw settings."""
    bounded_limit = max(1, min(int(limit), 100))
    rows = _rest(
        settings,
        "GET",
        "generation_jobs",
        params={
            "select": (
                "id,owner_id,kind,status,provider,model,settings,"
                "estimated_cost_usd,actual_cost_usd,currency,error_code,error_message,"
                "created_at,updated_at,completed_at"
            ),
            "or": (
                "(settings->>reconciliation_required.eq.true,"
                "and(status.eq.succeeded,actual_cost_usd.is.null))"
            ),
            "order": "updated_at.asc",
            "limit": str(bounded_limit),
        },
    )
    if not isinstance(rows, list):
        raise HTTPException(status_code=502, detail="Reconciliation queue returned an invalid response.")

    result: list[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_settings = row.get("settings")
        job_settings = raw_settings if isinstance(raw_settings, dict) else {}
        required = job_settings.get("reconciliation_required") is True
        cost_unknown = row.get("status") == "succeeded" and row.get("actual_cost_usd") is None
        if not required and not cost_unknown:
            continue

        submission_state = job_settings.get("submission_state")
        if submission_state == "unknown":
            category = "unknown_submit"
        elif submission_state == "submitting":
            category = "submitting"
        elif submission_state == "rejected":
            category = "known_rejection"
        elif row.get("status") == "succeeded":
            category = "provider_accepted"
        elif cost_unknown:
            category = "unknown_cost"
        else:
            category = "needs_review"

        # Explicit allow-list: never expose prompts, full settings, object paths,
        # provider payloads, tokens, or credentials to the admin browser.
        result.append({
            "job_id": row.get("id"),
            "owner_id": row.get("owner_id"),
            "kind": row.get("kind"),
            "status": row.get("status"),
            "provider": row.get("provider"),
            "model": row.get("model"),
            "category": category,
            "submission_state": submission_state if isinstance(submission_state, str) else None,
            "reconciliation_required": required,
            "submission_started_at": job_settings.get("submission_started_at"),
            "estimated_cost_usd": row.get("estimated_cost_usd"),
            "actual_cost_usd": row.get("actual_cost_usd"),
            "cost_unknown": cost_unknown,
            "currency": row.get("currency") or "USD",
            "error_code": row.get("error_code"),
            "error_message": row.get("error_message"),
            "created_at": row.get("created_at"),
            "updated_at": row.get("updated_at"),
            "completed_at": row.get("completed_at"),
        })
    return result
