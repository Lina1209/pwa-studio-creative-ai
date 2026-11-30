"""One bounded, dependency-injected cycle for private media deletion.

This is orchestration logic only. The repository implementation must provide
atomic PostgreSQL claim/finalize transactions; no database or network client is
constructed here, and this module is not started by the web application.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable, Protocol, Sequence

from app.services.media_deletion_lifecycle import (
    DeletionEvent,
    DeletionLifecycle,
    finalize_deletion_event,
)
from app.services.media_deletion_policy import retry_delay_seconds
from app.services.media_deletion_storage_adapter import (
    StorageDeleteClient,
    delete_private_media_object,
)


@dataclass(frozen=True)
class ClaimedDeletion:
    event: DeletionEvent
    lifecycle: DeletionLifecycle
    object_path: str


class DeletionRepository(Protocol):
    """Trusted persistence boundary; implementations must use fenced SQL."""

    def claim_batch(
        self,
        *,
        now: datetime,
        batch_size: int,
        lease_seconds: int,
        lease_token_factory: Callable[[], str],
    ) -> Sequence[ClaimedDeletion]:
        """Atomically claim eligible rows with SKIP LOCKED and fencing fields."""

    def commit_finalization(
        self,
        *,
        claimed: ClaimedDeletion,
        event: DeletionEvent,
        lifecycle: DeletionLifecycle,
        now: datetime,
    ) -> bool:
        """CAS-update event+lifecycle in one transaction; false means stale lease."""


@dataclass(frozen=True)
class DeletionBatchResult:
    claimed: int
    completed: int
    retry_scheduled: int
    dead_lettered: int
    stale_or_lost_lease: int


def run_deletion_batch(
    repository: DeletionRepository,
    storage_client: StorageDeleteClient,
    *,
    now: datetime,
    batch_size: int = 10,
    lease_seconds: int = 120,
    lease_token_factory: Callable[[], str] = lambda: secrets.token_urlsafe(32),
    retry_delay_factory: Callable[[int], int] = retry_delay_seconds,
) -> DeletionBatchResult:
    """Run one bounded cycle; caller controls scheduling and process lifecycle."""
    if batch_size < 1 or batch_size > 100:
        raise ValueError("batch_size must be between 1 and 100")
    if lease_seconds < 1:
        raise ValueError("lease_seconds must be positive")

    claimed_items = repository.claim_batch(
        now=now,
        batch_size=batch_size,
        lease_seconds=lease_seconds,
        lease_token_factory=lease_token_factory,
    )
    completed = retry_scheduled = dead_lettered = stale = 0

    for item in claimed_items:
        event = item.event
        # Invalid owner/path data is quarantined via a permanent rejection;
        # the Storage client is never called for such a record.
        try:
            result = delete_private_media_object(
                storage_client,
                owner_id=event.owner_id,
                object_path=item.object_path,
            )
            status_code = result.status_code
            if status_code is None:
                status_code = 503  # safe retry mapping for transport failures
        except ValueError:
            status_code = 422

        next_attempt_at = None
        if status_code in (408, 425, 429) or 500 <= status_code <= 599:
            delay = retry_delay_factory(event.attempt_count)
            if delay < 0:
                raise ValueError("retry delay factory returned a negative value")
            next_attempt_at = now + timedelta(seconds=max(1, delay))

        updated_event, updated_lifecycle = finalize_deletion_event(
            event,
            item.lifecycle,
            lease_token=event.lease_token or "",
            lease_generation=event.lease_generation,
            storage_status=status_code,
            now=now,
            next_attempt_at=next_attempt_at,
        )
        committed = repository.commit_finalization(
            claimed=item,
            event=updated_event,
            lifecycle=updated_lifecycle,
            now=now,
        )
        if not committed:
            stale += 1
            continue
        if updated_event.state.value == "completed":
            completed += 1
        elif updated_event.state.value == "retry":
            retry_scheduled += 1
        else:
            dead_lettered += 1

    return DeletionBatchResult(
        claimed=len(claimed_items),
        completed=completed,
        retry_scheduled=retry_scheduled,
        dead_lettered=dead_lettered,
        stale_or_lost_lease=stale,
    )
