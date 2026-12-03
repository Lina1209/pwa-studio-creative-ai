"""Provider-free transactional outbox and worker claim contract.

Pure domain validation only. A production adapter must atomically insert the
job and outbox event, claim events under row locks, persist lease expiry and
fencing tokens, and acknowledge/retry using compare-and-swap semantics.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class OutboxContractError(ValueError):
    """An outbox or worker operation violates its contract."""


class OutboxState(str, Enum):
    PENDING = "pending"
    LEASED = "leased"
    DELIVERED = "delivered"
    DEAD = "dead"


@dataclass(frozen=True, slots=True)
class OutboxIdentity:
    job_id: str
    event_type: str
    event_key: str

    def __post_init__(self) -> None:
        for name, value in (
            ("job_id", self.job_id),
            ("event_type", self.event_type),
            ("event_key", self.event_key),
        ):
            if not isinstance(value, str) or not value.strip():
                raise OutboxContractError(f"{name} is required.")


@dataclass(frozen=True, slots=True)
class OutboxLease:
    event_key: str
    worker_id: str
    fencing_token: int
    attempt: int

    def __post_init__(self) -> None:
        if not isinstance(self.event_key, str) or not self.event_key.strip():
            raise OutboxContractError("Event key is required.")
        if not isinstance(self.worker_id, str) or not self.worker_id.strip():
            raise OutboxContractError("Worker ID is required.")
        for name, value in (
            ("fencing token", self.fencing_token),
            ("attempt", self.attempt),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise OutboxContractError(f"{name} must be a positive integer.")


def validate_claim(state: OutboxState, *, lease_expired: bool) -> None:
    """Pending events are claimable; leased events only after expiry."""
    if not isinstance(state, OutboxState):
        raise OutboxContractError("Unknown outbox state.")
    if state is OutboxState.PENDING:
        return
    if state is OutboxState.LEASED and lease_expired is True:
        return
    raise OutboxContractError("Outbox event is not currently claimable.")


def validate_lease_write(supplied: OutboxLease, current: OutboxLease | None) -> None:
    """Acknowledge/retry requires the exact current lease, including fencing token."""
    if current is None or supplied != current:
        raise OutboxContractError("Stale or missing outbox lease.")


def validate_acknowledgement(
    state: OutboxState,
    supplied: OutboxLease,
    current: OutboxLease | None,
) -> None:
    if state is not OutboxState.LEASED:
        raise OutboxContractError("Only a leased event can be acknowledged.")
    validate_lease_write(supplied, current)


def validate_retry(
    state: OutboxState,
    supplied: OutboxLease,
    current: OutboxLease | None,
    *,
    max_attempts: int,
) -> OutboxState:
    """A failed delivery returns to pending or becomes dead after the attempt cap."""
    if isinstance(max_attempts, bool) or not isinstance(max_attempts, int) or max_attempts < 1:
        raise OutboxContractError("max_attempts must be a positive integer.")
    if state is not OutboxState.LEASED:
        raise OutboxContractError("Only a leased event can be retried.")
    validate_lease_write(supplied, current)
    return OutboxState.DEAD if supplied.attempt >= max_attempts else OutboxState.PENDING


def validate_event_replay(
    incoming: OutboxIdentity,
    existing: OutboxIdentity | None,
) -> bool:
    """Unique event key may replay only for the same job and event type."""
    if existing is None:
        return False
    if incoming != existing:
        raise OutboxContractError("Outbox event key was reused for a different event.")
    return True
