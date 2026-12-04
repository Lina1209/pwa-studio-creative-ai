"""Atomic reservation wrapper for per-owner generation quotas."""
from __future__ import annotations

from fastapi import HTTPException


def create_job_with_quota(
    settings,
    owner_id: str,
    kind: str,
    limit: int,
    window_seconds: int,
    create_job,
    rest_call,
):
    """Reserve capacity in Postgres, create the job, then release the temporary hold."""
    reservation = rest_call(
        settings, "POST", "rpc/reserve_generation_quota",
        json_body={
            "p_owner_id": owner_id,
            "p_kind": kind,
            "p_limit": limit,
            "p_window_seconds": window_seconds,
        },
    )
    if not isinstance(reservation, dict) or reservation.get("allowed") is not True:
        raise HTTPException(status_code=429, detail="Достигнут лимит генераций. Попробуйте позже.")
    reservation_id = reservation.get("reservation_id")
    if not reservation_id:
        raise HTTPException(status_code=503, detail="Не удалось зарезервировать лимит генерации.")
    try:
        return create_job()
    finally:
        try:
            rest_call(
                settings, "POST", "rpc/release_generation_quota",
                json_body={"p_reservation_id": reservation_id},
            )
        except Exception:
            # Reservation expires automatically; do not hide the job result.
            pass
