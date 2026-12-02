"""Fail-closed, no-provider policy primitives for Pixel Work.

This module is intentionally disconnected from FastAPI, Supabase, LiteLLM,
GitHub write APIs, and external tools. It validates a proposed plan only.
The in-memory WorkBudget is a test/prototype input, not a production ledger.
"""
from dataclasses import dataclass
from enum import Enum


class WorkTaskKind(str, Enum):
    RESEARCH = "research"
    REPOSITORY_AUDIT = "repository_audit"
    CODE_REVIEW = "code_review"
    DOCUMENT = "document"


class WorkAction(str, Enum):
    READ_REPOSITORY = "read_repository"
    SEARCH_WEB = "search_web"
    ANALYZE_FILES = "analyze_files"
    CREATE_BRANCH = "create_branch"
    WRITE_FILE = "write_file"
    RUN_CODE = "run_code"
    DEPLOY = "deploy"
    DATABASE_WRITE = "database_write"
    MERGE = "merge"
    CHARGE_PAYMENT = "charge_payment"
    DELETE_ASSET = "delete_asset"


@dataclass(frozen=True)
class WorkBudget:
    """Synthetic allowance used only by this non-persistent prototype."""
    remaining_tasks: int
    max_input_chars: int = 20_000
    max_output_tokens: int = 4_000
    max_estimated_tokens: int = 8_000


@dataclass(frozen=True)
class WorkDecision:
    allowed: bool
    reason: str
    estimated_input_tokens: int = 0


READ_ONLY_ACTIONS = frozenset({
    WorkAction.READ_REPOSITORY,
    WorkAction.SEARCH_WEB,
    WorkAction.ANALYZE_FILES,
})


def estimate_input_tokens(text: str) -> int:
    """Provider-independent planning heuristic; never a billing measurement."""
    return (len(text) + 2) // 3


def authorize_work_request(
    *,
    task_kind: WorkTaskKind,
    instruction: str,
    budget: WorkBudget,
) -> WorkDecision:
    """Validate a bounded plan without contacting a model or tool."""
    if not isinstance(task_kind, WorkTaskKind):
        return WorkDecision(False, "unsupported_task_kind")
    if not isinstance(instruction, str) or not instruction.strip():
        return WorkDecision(False, "empty_instruction")
    if not isinstance(budget, WorkBudget):
        return WorkDecision(False, "invalid_budget_configuration")
    limits = (
        budget.remaining_tasks,
        budget.max_input_chars,
        budget.max_output_tokens,
        budget.max_estimated_tokens,
    )
    if any(type(value) is not int or value < 0 for value in limits):
        return WorkDecision(False, "invalid_budget_configuration")
    if budget.remaining_tasks == 0:
        return WorkDecision(False, "work_budget_exhausted")
    if budget.max_input_chars == 0 or budget.max_output_tokens == 0:
        return WorkDecision(False, "invalid_budget_configuration")
    if len(instruction) > budget.max_input_chars:
        return WorkDecision(False, "input_limit_exceeded")
    estimate = estimate_input_tokens(instruction)
    if estimate > budget.max_estimated_tokens:
        return WorkDecision(False, "estimated_token_limit_exceeded", estimate)
    return WorkDecision(True, "policy_approved_for_planning_only", estimate)


def is_action_allowed(action: WorkAction) -> bool:
    """Only read-only capability labels pass this prototype policy."""
    return isinstance(action, WorkAction) and action in READ_ONLY_ACTIONS
