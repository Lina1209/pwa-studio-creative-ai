"""Pure state-transition model for a future media deletion outbox worker.

No persistence, clocks, randomness, network, or Storage access lives here.
The database implementation must preserve these transitions transactionally.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum

from app.services.media_deletion_policy import (
    MAX_DELETE_ATTEMPTS,
    StorageDeleteOutcome,
    classify_storage_delete_status,
)


class DeletionEventState(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    RETRY = "retry"
    COMPLETED = "completed"
    DEAD_LETTER = "dead_letter"


class AssetDeletionState(str, Enum):
    ACTIVE = "active"
    PENDING_STORAGE_DELETE = "pending_storage_delete"
    COMPLETED = "completed"
    DEAD_LETTER = "dead_letter"


@dataclass(frozen=True)
class DeletionEvent:
    event_id: str
    asset_id: str
    owner_id: str
    state: DeletionEventState = DeletionEventState.PENDING
    attempt_count: int = 0
    available_at: datetime | None = None
    lease_token: str | None = None
    lease_expires_at: datetime | None = None
    lease_generation: int = 0
    last_error_code: str | None = None


@dataclass(frozen=True)
class DeletionLifecycle:
    asset_id: str
    owner_id: str
    state: AssetDeletionState = AssetDeletionState.ACTIVE
    completed_at: datetime | None = None


def request_deletion(
    lifecycle: DeletionLifecycle | None,
    event: DeletionEvent | None,
    *,
    asset_id: str,
    owner_id: str,
    event_id: str,
    now: datetime,
) -> tuple[DeletionLifecycle, DeletionEvent, bool]:
    """Idempotent request model; returns lifecycle, event, and created flag."""
    if lifecycle is not None:
        if lifecycle.asset_id != asset_id or lifecycle.owner_id != owner_id:
            raise ValueError("asset ownership mismatch")
        if lifecycle.state != AssetDeletionState.ACTIVE:
            if event is None:
                raise ValueError("existing lifecycle requires its outbox event")
            return lifecycle, event, False
    if event is not None:
        if event.asset_id != asset_id or event.owner_id != owner_id:
            raise ValueError("outbox ownership mismatch")
        return (
            lifecycle or DeletionLifecycle(asset_id=asset_id, owner_id=owner_id,
                                            state=AssetDeletionState.PENDING_STORAGE_DELETE),
            event,
            False,
        )
    new_lifecycle = DeletionLifecycle(
        asset_id=asset_id,
        owner_id=owner_id,
        state=AssetDeletionState.PENDING_STORAGE_DELETE,
    )
    new_event = DeletionEvent(
        event_id=event_id,
        asset_id=asset_id,
        owner_id=owner_id,
        state=DeletionEventState.PENDING,
        available_at=now,
    )
    return new_lifecycle, new_event, True


def claim_deletion_event(
    event: DeletionEvent,
    *,
    now: datetime,
    lease_token: str,
    lease_seconds: int,
) -> DeletionEvent | None:
    """Claim eligible event; expired leases are fenced by token + generation."""
    if not lease_token or lease_seconds < 1:
        raise ValueError("a lease token and positive lease duration are required")
    if event.state in (DeletionEventState.COMPLETED, DeletionEventState.DEAD_LETTER):
        return None
    if event.state == DeletionEventState.PROCESSING:
        if event.lease_expires_at is None or event.lease_expires_at > now:
            return None
    elif event.available_at is not None and event.available_at > now:
        return None
    return replace(
        event,
        state=DeletionEventState.PROCESSING,
        attempt_count=event.attempt_count + 1,
        lease_token=lease_token,
        lease_expires_at=now.replace() + __import__("datetime").timedelta(seconds=lease_seconds),
        lease_generation=event.lease_generation + 1,
    )


def finalize_deletion_event(
    event: DeletionEvent,
    lifecycle: DeletionLifecycle,
    *,
    lease_token: str,
    lease_generation: int,
    storage_status: int,
    now: datetime,
    next_attempt_at: datetime | None = None,
) -> tuple[DeletionEvent, DeletionLifecycle]:
    """Finalize only the current lease; stale workers cannot change state."""
    if (
        event.state != DeletionEventState.PROCESSING
        or not lease_token
        or event.lease_token != lease_token
        or event.lease_generation != lease_generation
        or event.lease_expires_at is None
        or event.lease_expires_at <= now
    ):
        raise ValueError("stale or invalid deletion lease")
    if lifecycle.asset_id != event.asset_id or lifecycle.owner_id != event.owner_id:
        raise ValueError("lifecycle ownership mismatch")

    decision = classify_storage_delete_status(storage_status)
    cleared = {"lease_token": None, "lease_expires_at": None}
    if decision.outcome == StorageDeleteOutcome.COMPLETED:
        return (
            replace(event, state=DeletionEventState.COMPLETED, last_error_code=None, **cleared),
            replace(lifecycle, state=AssetDeletionState.COMPLETED, completed_at=now),
        )
    if decision.outcome == StorageDeleteOutcome.RETRY and event.attempt_count < MAX_DELETE_ATTEMPTS:
        if next_attempt_at is None or next_attempt_at < now:
            raise ValueError("retry requires a future availability time")
        return (
            replace(event, state=DeletionEventState.RETRY, available_at=next_attempt_at,
                    last_error_code=decision.reason, **cleared),
            replace(lifecycle, state=AssetDeletionState.PENDING_STORAGE_DELETE),
        )
    terminal_state = (
        DeletionEventState.DEAD_LETTER
        if decision.outcome == StorageDeleteOutcome.DEAD_LETTER
        or (decision.outcome == StorageDeleteOutcome.RETRY and event.attempt_count >= MAX_DELETE_ATTEMPTS)
        else DeletionEventState.DEAD_LETTER
    )
    return (
        replace(event, state=terminal_state, last_error_code=decision.reason, **cleared),
        replace(lifecycle, state=AssetDeletionState.DEAD_LETTER),
    )
