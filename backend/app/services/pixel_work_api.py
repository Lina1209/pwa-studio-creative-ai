"""Authenticated Pixel Work API boundary.

The endpoint is deliberately fail-closed until a durable admission adapter is
wired. It validates the caller and request shape, but never creates a task,
charges a budget, calls a provider, enqueues work, or accesses the database.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.services.auth import StudioUser, get_current_user
from app.services.work_policy import WorkTaskKind

router = APIRouter()


class PixelWorkPlanRequest(BaseModel):
    """Only user intent is accepted; identity, account, pricing and approvals are server-owned."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    instruction: str = Field(min_length=1, max_length=20_000)
    task_kind: WorkTaskKind


@router.post("/plan", status_code=503)
def plan_pixel_work(
    payload: PixelWorkPlanRequest,
    user: StudioUser = Depends(get_current_user),
):
    """Authenticated planning endpoint; unavailable until durable admission is integrated."""
    if user.role not in {"admin", "creator"}:
        raise HTTPException(status_code=403, detail="This account cannot request Pixel Work.")
    # No synthetic allowance or in-memory plan is presented as a real task.
    # The next implementation step must wire trusted usage snapshots and the
    # atomic studio-account admission RPC before this endpoint can plan/admit.
    raise HTTPException(
        status_code=503,
        detail="Pixel Work admission is not configured; no task was created.",
    )
