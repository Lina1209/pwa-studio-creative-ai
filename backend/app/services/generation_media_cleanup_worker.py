"""One bounded, dependency-injected cycle for generated-media orphan cleanup.

This module is not started by FastAPI and has no database scheduler. A future
worker process must inject a repository that calls the service-role-only 0017
lease RPCs. Storage I/O is limited to one exact object in the fixed private
bucket; no prefix deletion or user-controlled bucket is accepted.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Callable, Protocol, Sequence
from uuid import UUID

import httpx

from app.services.generation_private_storage import BUCKET, _validated_path


@dataclass(frozen=True)
class ClaimedGenerationCleanup:
    cleanup_job_id: UUID
    owner_id: UUID
    object_path: str
    reason_code: str
    attempt_count: int
    lease_token: UUID


class GenerationCleanupRepository(Protocol):
    def claim_batch(
        self, *, worker_id: str, batch_size: int, lease_seconds: int
    ) -> Sequence[ClaimedGenerationCleanup]:
        """Call the atomic claim RPC; return only rows carrying fresh lease tokens."""

    def is_referenced(self, claim: ClaimedGenerationCleanup) -> bool:
        """Check whether a canonical media row already references this exact object."""

    def complete(self, claim: ClaimedGenerationCleanup) -> bool:
        """Call the fenced completion RPC; false means the lease is stale."""

    def fail(
        self,
        claim: ClaimedGenerationCleanup,
        *,
        error_code: str,
        retryable: bool,
        retry_after_seconds: int,
    ) -> str:
        """Call the fenced failure RPC; return retry/dead_letter/stale_lease."""


class GenerationCleanupStorage(Protocol):
    def delete_status(self, *, bucket: str, object_path: str) -> int:
        """Delete one exact object; return only HTTP status, never response text."""


@dataclass(frozen=True)
class GenerationCleanupBatchResult:
    claimed: int
    completed: int
    retry_scheduled: int
    dead_lettered: int
    stale_or_lost_lease: int


def retry_delay_seconds(attempt: int, *, randbelow: Callable[[int], int] = secrets.randbelow) -> int:
    """Full-jitter exponential backoff, capped at six hours."""
    if not isinstance(attempt, int) or isinstance(attempt, bool) or attempt < 1:
        raise ValueError("attempt must be a positive integer")
    ceiling = min(21600, 30 * (2 ** min(attempt - 1, 10)))
    return max(1, randbelow(ceiling + 1))


def _validated_owner_path(owner_id: UUID, object_path: str) -> str:
    if not isinstance(owner_id, UUID):
        raise ValueError("cleanup_owner_invalid")
    path = _validated_path(BUCKET, object_path)
    if not path.startswith(f"{str(owner_id)}/generated/"):
        raise ValueError("cleanup_owner_path_mismatch")
    return path


def _classify_status(status: int) -> tuple[str, bool]:
    if isinstance(status, bool) or not isinstance(status, int):
        return "storage_invalid_status", False
    if status in (200, 204, 404):
        return "completed", False
    if status in (408, 425, 429) or 500 <= status <= 599:
        return "storage_transient_failure", True
    if status in (401, 403):
        return "storage_operator_action_required", False
    if 400 <= status <= 499:
        return "storage_permanent_rejection", False
    return "storage_unexpected_status", False


def run_generation_cleanup_batch(
    repository: GenerationCleanupRepository,
    storage: GenerationCleanupStorage,
    *,
    worker_id: str,
    batch_size: int = 10,
    lease_seconds: int = 120,
    retry_delay_factory: Callable[[int], int] = retry_delay_seconds,
) -> GenerationCleanupBatchResult:
    """Run one bounded cycle; the caller owns scheduling and process lifecycle."""
    if not isinstance(worker_id, str) or not 1 <= len(worker_id.strip()) <= 100:
        raise ValueError("worker_id must contain 1–100 characters")
    if not isinstance(batch_size, int) or isinstance(batch_size, bool) or not 1 <= batch_size <= 20:
        raise ValueError("batch_size must be between 1 and 20")
    if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool) or not 30 <= lease_seconds <= 1800:
        raise ValueError("lease_seconds must be between 30 and 1800")

    claims = repository.claim_batch(
        worker_id=worker_id.strip(),
        batch_size=batch_size,
        lease_seconds=lease_seconds,
    )
    completed = retry_scheduled = dead_lettered = stale = 0

    for claim in claims:
        try:
            path = _validated_owner_path(claim.owner_id, claim.object_path)
            # A queued orphan can become a canonical asset before this worker
            # reaches it. Never delete an object currently referenced by media.
            if repository.is_referenced(claim):
                if repository.complete(claim):
                    completed += 1
                else:
                    stale += 1
                continue
            status = storage.delete_status(bucket=BUCKET, object_path=path)
        except ValueError as exc:
            # Persist only a fixed safe code; never copy arbitrary exception text.
            safe_code = str(exc) if str(exc) in {
                "private_media_path_rejected",
                "cleanup_owner_invalid",
                "cleanup_owner_path_mismatch",
            } else "cleanup_validation_failed"
            result = repository.fail(
                claim, error_code=safe_code, retryable=False,
                retry_after_seconds=1,
            )
        except (TimeoutError, ConnectionError, OSError, httpx.TimeoutException, httpx.NetworkError):
            delay = retry_delay_factory(claim.attempt_count)
            if not isinstance(delay, int) or isinstance(delay, bool) or not 1 <= delay <= 21600:
                raise ValueError("retry delay must be between 1 and 21600 seconds")
            result = repository.fail(
                claim, error_code="storage_transport_failure", retryable=True,
                retry_after_seconds=delay,
            )
        else:
            outcome, retryable = _classify_status(status)
            if outcome == "completed":
                if repository.complete(claim):
                    completed += 1
                else:
                    stale += 1
                continue
            delay = 1
            if retryable:
                delay = retry_delay_factory(claim.attempt_count)
                if not isinstance(delay, int) or isinstance(delay, bool) or not 1 <= delay <= 21600:
                    raise ValueError("retry delay must be between 1 and 21600 seconds")
            result = repository.fail(
                claim, error_code=outcome, retryable=retryable,
                retry_after_seconds=delay,
            )

        if result == "stale_lease":
            stale += 1
        elif result == "retry":
            retry_scheduled += 1
        else:
            # Includes permanent rejection, 401/403 operator action, exhausted
            # retries, and unknown repository outcomes: fail closed to review.
            dead_lettered += 1

    return GenerationCleanupBatchResult(
        claimed=len(claims),
        completed=completed,
        retry_scheduled=retry_scheduled,
        dead_lettered=dead_lettered,
        stale_or_lost_lease=stale,
    )
