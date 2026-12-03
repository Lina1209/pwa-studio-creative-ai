"""Non-executing Pixel Work plan builder.

A plan is not a queued task. This module does not persist, enqueue, execute,
call an AI provider, or invoke any external tool.
"""
from dataclasses import dataclass
from uuid import UUID, uuid4

from app.services.work_policy import (
    WorkBudget,
    WorkDecision,
    WorkTaskKind,
    authorize_work_request,
)


@dataclass(frozen=True)
class WorkPlan:
    task_id: UUID
    requested_by_user_id: str
    agent_id: str
    task_kind: WorkTaskKind
    status: str
    instruction: str
    estimated_input_tokens: int
    max_output_tokens: int
    allowed_actions: tuple[str, ...]
    execution_started: bool = False


@dataclass(frozen=True)
class WorkPlanResult:
    plan: WorkPlan | None
    decision: WorkDecision


def create_work_plan(
    *,
    requested_by_user_id: str,
    instruction: str,
    task_kind: WorkTaskKind,
    budget: WorkBudget,
) -> WorkPlanResult:
    """Build a plan using an owner ID supplied by a future trusted auth layer.

    Any future API must derive requested_by_user_id from verified Supabase JWT claims,
    never from request JSON. This function itself does not authenticate users.
    """
    if not isinstance(requested_by_user_id, str) or not requested_by_user_id.strip():
        return WorkPlanResult(None, WorkDecision(False, "authenticated_owner_required"))

    decision = authorize_work_request(
        task_kind=task_kind,
        instruction=instruction,
        budget=budget,
    )
    if not decision.allowed:
        return WorkPlanResult(None, decision)

    plan = WorkPlan(
        task_id=uuid4(),
        requested_by_user_id=requested_by_user_id,
        agent_id="pixel_work",
        task_kind=task_kind,
        status="planned_not_queued",
        instruction=instruction.strip(),
        estimated_input_tokens=decision.estimated_input_tokens,
        max_output_tokens=budget.max_output_tokens,
        allowed_actions=("read_repository", "search_web", "analyze_files"),
        execution_started=False,
    )
    return WorkPlanResult(plan, decision)
