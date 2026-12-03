"""Provider-free durable generation job lifecycle and worker fencing contract.

This module is a pure domain boundary: it performs no persistence, network calls,
provider submissions, billing, or storage writes. Production implementations must
enforce these invariants transactionally with database constraints and row locks.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class JobLifecycleError(ValueError):
    """A job or worker operation violates the lifecycle contract."""


class GenerationState(str, Enum):
    CREATED = "created"
    RESERVED = "reserved"
    QUEUED = "queued"
    SUBMITTING = "submitting"
    SUBMITTED = "submitted"
    RUNNING = "running"
    COLLECTING = "collecting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCEL_REQUESTED = "cancel_requested"
    CANCELLED = "cancelled"
    UNKNOWN_OUTCOME = "unknown_outcome"
    RECONCILIATION_REQUIRED = "reconciliation_required"


TERMINAL_STATES = frozenset({
    GenerationState.SUCCEEDED,
    GenerationState.FAILED,
    GenerationState.CANCELLED,
})

_ALLOWED = {
    GenerationState.CREATED: {GenerationState.RESERVED, GenerationState.FAILED},
    GenerationState.RESERVED: {GenerationState.QUEUED, GenerationState.FAILED},
    GenerationState.QUEUED: {GenerationState.SUBMITTING, GenerationState.FAILED},
    GenerationState.SUBMITTING: {
        GenerationState.SUBMITTED, GenerationState.RUNNING,
        GenerationState.COLLECTING, GenerationState.FAILED,
        GenerationState.UNKNOWN_OUTCOME,
    },
    GenerationState.SUBMITTED: {
        GenerationState.RUNNING, GenerationState.COLLECTING,
        GenerationState.FAILED, GenerationState.CANCEL_REQUESTED,
        GenerationState.UNKNOWN_OUTCOME,
    },
    GenerationState.RUNNING: {
        GenerationState.COLLECTING, GenerationState.FAILED,
        GenerationState.CANCEL_REQUESTED, GenerationState.UNKNOWN_OUTCOME,
    },
    GenerationState.COLLECTING: {
        GenerationState.SUCCEEDED, GenerationState.FAILED,
        GenerationState.RECONCILIATION_REQUIRED,
    },
    GenerationState.CANCEL_REQUESTED: {
        GenerationState.CANCELLED, GenerationState.RUNNING,
        GenerationState.COLLECTING, GenerationState.RECONCILIATION_REQUIRED,
    },
    GenerationState.UNKNOWN_OUTCOME: {
        GenerationState.RECONCILIATION_REQUIRED,
    },
    GenerationState.RECONCILIATION_REQUIRED: {
        GenerationState.SUCCEEDED, GenerationState.FAILED,
        GenerationState.CANCELLED, GenerationState.UNKNOWN_OUTCOME,
    },
    GenerationState.SUCCEEDED: set(),
    GenerationState.FAILED: set(),
    GenerationState.CANCELLED: set(),
}


def validate_transition(current: GenerationState, target: GenerationState) -> None:
    if not isinstance(current, GenerationState) or not isinstance(target, GenerationState):
        raise JobLifecycleError("Job states must be GenerationState values.")
    if target not in _ALLOWED[current]:
        raise JobLifecycleError(
            f"Invalid generation transition: {current.value} -> {target.value}."
        )


@dataclass(frozen=True, slots=True)
class WorkerLease:
    job_id: str
    worker_id: str
    fencing_token: int
    attempt: int

    def __post_init__(self) -> None:
        if (
            not isinstance(self.job_id, str) or not self.job_id.strip()
            or not isinstance(self.worker_id, str) or not self.worker_id.strip()
        ):
            raise JobLifecycleError("Job and worker identifiers are required.")
        if (
            isinstance(self.fencing_token, bool)
            or not isinstance(self.fencing_token, int)
            or self.fencing_token < 1
        ):
            raise JobLifecycleError("Fencing token must be a positive integer.")
        if (
            isinstance(self.attempt, bool)
            or not isinstance(self.attempt, int)
            or self.attempt < 1
        ):
            raise JobLifecycleError("Attempt must be a positive integer.")


def validate_worker_write(
    supplied: WorkerLease,
    current: WorkerLease | None,
) -> None:
    """Reject writes from expired/replaced workers; caller checks lease expiry in DB."""
    if current is None:
        raise JobLifecycleError("No active worker lease exists.")
    if supplied != current:
        raise JobLifecycleError("Stale worker lease; fencing token or lease owner changed.")


def may_resubmit_after_ambiguous_submit(state: GenerationState) -> bool:
    """Ambiguous provider submissions are never blindly resubmitted."""
    if state in {
        GenerationState.UNKNOWN_OUTCOME,
        GenerationState.RECONCILIATION_REQUIRED,
    }:
        return False
    return state in {GenerationState.CREATED, GenerationState.RESERVED, GenerationState.QUEUED}


@dataclass(frozen=True, slots=True)
class SettlementRecord:
    job_id: str
    settlement_key: str
    amount_micros: int
    outcome: str


def validate_settlement_replay(
    incoming: SettlementRecord,
    existing: SettlementRecord | None,
) -> bool:
    """Return True for an exact replay; reject key reuse with changed settlement data."""
    if (
        not isinstance(incoming.job_id, str) or not incoming.job_id.strip()
        or not isinstance(incoming.settlement_key, str)
        or not incoming.settlement_key.strip()
    ):
        raise JobLifecycleError("Job and settlement identifiers are required.")
    if (
        isinstance(incoming.amount_micros, bool)
        or not isinstance(incoming.amount_micros, int)
        or incoming.amount_micros < 0
    ):
        raise JobLifecycleError("Settlement amount must be a non-negative integer.")
    if incoming.outcome not in {"capture", "release", "no_charge"}:
        raise JobLifecycleError("Unsupported settlement outcome.")
    if existing is None:
        return False
    if incoming != existing:
        raise JobLifecycleError("Settlement key was reused with different settlement data.")
    return True
