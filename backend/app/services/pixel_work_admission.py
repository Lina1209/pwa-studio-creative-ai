"""Authenticated, non-executing Pixel Work admission boundary.

This is a planning-only boundary. It accepts the verified StudioUser object
created by the JWT dependency; it never accepts a requester ID from request data.
No database, provider, queue, or external tool is contacted here.
"""
from dataclasses import dataclass

from app.services.auth import StudioUser
from app.services.work_dispatcher import WorkPlan, create_work_plan
from app.services.work_policy import WorkBudget, WorkDecision, WorkTaskKind


@dataclass(frozen=True)
class PixelWorkServerPolicy:
    """Server-owned configuration; never construct this from an API request."""
    enabled: bool
    budget_account_id: str


@dataclass(frozen=True)
class PixelWorkAdmission:
    plan: WorkPlan | None
    decision: WorkDecision
    budget_account_id: str | None


def plan_authenticated_pixel_work(
    *,
    principal: StudioUser,
    instruction: str,
    task_kind: WorkTaskKind,
    budget: WorkBudget,
    server_policy: PixelWorkServerPolicy,
) -> PixelWorkAdmission:
    """Create a plan from a verified principal and server-owned account policy."""
    if type(principal) is not StudioUser or not principal.user_id.strip():
        return PixelWorkAdmission(
            None, WorkDecision(False, "verified_user_required"), None
        )
    if type(server_policy) is not PixelWorkServerPolicy:
        return PixelWorkAdmission(
            None, WorkDecision(False, "invalid_server_policy"), None
        )
    account_id = server_policy.budget_account_id
    if not isinstance(account_id, str) or not account_id.strip():
        return PixelWorkAdmission(
            None, WorkDecision(False, "pixel_budget_account_not_configured"), None
        )
    if not server_policy.enabled:
        return PixelWorkAdmission(
            None, WorkDecision(False, "pixel_work_disabled"), account_id
        )

    result = create_work_plan(
        requested_by_user_id=principal.user_id,
        instruction=instruction,
        task_kind=task_kind,
        budget=budget,
    )
    return PixelWorkAdmission(result.plan, result.decision, account_id)
