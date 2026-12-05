"""Durable pre-submit markers for potentially billable provider requests."""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException


def mark_provider_submission_started(settings, owner_id: str, job: dict, rest_call, *,
                                     provider: str, model: str) -> None:
    """Persist a non-retryable in-flight marker before making the provider call.

    If this write cannot be confirmed, fail closed: the caller must not contact
    the provider. A process crash after this write leaves a durable
    reconciliation_required marker instead of an apparently untouched job.
    """
    job_id = job.get("id") if isinstance(job, dict) else None
    if not job_id:
        raise HTTPException(status_code=503, detail="Не удалось определить задание перед отправкой провайдеру.")

    settings_data = job.get("settings") if isinstance(job.get("settings"), dict) else {}
    now = datetime.now(timezone.utc).isoformat()
    try:
        rows = rest_call(
            settings, "PATCH", "generation_jobs",
            params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}",
                    "status": "eq.processing"},
            json_body={
                "status": "processing",
                "provider": provider,
                "model": model,
                "settings": {
                    **settings_data,
                    "submission_state": "submitting",
                    "submission_started_at": now,
                    "reconciliation_required": True,
                },
                "updated_at": now,
            },
            headers={"Prefer": "return=representation"},
        )
        if rows is not True and (not isinstance(rows, list) or not rows):
            raise RuntimeError("pre-submit marker was not confirmed")
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail="Не удалось надёжно зафиксировать отправку. Провайдер не вызывался; обновите задание и попробуйте позже.",
        ) from exc
