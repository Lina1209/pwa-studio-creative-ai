"""Safe, deterministic planning for the first PWA Studio specialist roles.

This module does not call models, tools, providers, databases, or external agents.
It only returns an allowlisted execution plan for later, separately reviewed work.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class AgentRole:
    role_id: str
    display_name: str
    purpose: str
    access_level: str
    can_execute_changes: bool = False


ROLES: Final[dict[str, AgentRole]] = {
    "architect": AgentRole(
        role_id="architect",
        display_name="Архитектор",
        purpose="Разложить задачу на компоненты, зависимости и безопасные этапы.",
        access_level="plan_only",
    ),
    "security_reviewer": AgentRole(
        role_id="security_reviewer",
        display_name="Ревьюер безопасности",
        purpose="Проверить границы доступа, приватность, угрозы и безопасные отказы.",
        access_level="read_only_review",
    ),
    "reality_checker": AgentRole(
        role_id="reality_checker",
        display_name="Reality Checker",
        purpose="Сформировать проверяемые критерии и оценить доказательства готовности.",
        access_level="test_plan_only",
    ),
}

# Each task type maps to a fixed, ordered set. User text never selects tools or roles.
TASK_ROLE_MAP: Final[dict[str, tuple[str, ...]]] = {
    "feature_design": ("architect", "security_reviewer", "reality_checker"),
    "security_review": ("security_reviewer", "reality_checker"),
    "release_readiness": ("reality_checker", "security_reviewer"),
    "technical_planning": ("architect", "reality_checker"),
}

MAX_PLAN_ROLES: Final[int] = 3


@dataclass(frozen=True)
class AgentPlan:
    task_type: str
    roles: tuple[AgentRole, ...]
    mode: str = "dry_run"
    external_calls_enabled: bool = False
    write_access_enabled: bool = False


def build_agent_plan(task_type: str) -> AgentPlan:
    """Build a side-effect-free plan for a known task category."""
    if not isinstance(task_type, str):
        raise ValueError("Unsupported task type.")
    normalized = task_type.strip().lower()
    role_ids = TASK_ROLE_MAP.get(normalized)
    if role_ids is None or len(role_ids) > MAX_PLAN_ROLES:
        raise ValueError("Unsupported task type.")
    return AgentPlan(
        task_type=normalized,
        roles=tuple(ROLES[role_id] for role_id in role_ids),
    )


def serialize_agent_plan(plan: AgentPlan) -> dict:
    """Return a safe public representation; never include prompts or credentials."""
    return {
        "task_type": plan.task_type,
        "mode": plan.mode,
        "external_calls_enabled": plan.external_calls_enabled,
        "write_access_enabled": plan.write_access_enabled,
        "roles": [
            {
                "role_id": role.role_id,
                "display_name": role.display_name,
                "purpose": role.purpose,
                "access_level": role.access_level,
                "can_execute_changes": role.can_execute_changes,
            }
            for role in plan.roles
        ],
    }
