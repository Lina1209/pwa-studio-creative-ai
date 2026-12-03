"""Provider-status reconciliation worker; it never submits or refunds jobs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from app.services.generation_outbox_worker import ClaimedGenerationEvent
from app.services.provider_adapter import (
    GenerationProviderAdapter, ProviderJobStatus, ProviderStatus,
)


@dataclass(frozen=True, slots=True)
class ReconciliationJob:
    job_id: str
    provider: str
    model: str
    provider_job_id: str

    def __post_init__(self) -> None:
        for name in ("job_id", "provider", "model", "provider_job_id"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} is required")


class ReconciliationRepository(Protocol):
    def claim(
        self, *, worker_id: str, limit: int, lease_seconds: int,
        allow_expired_reclaim: bool, event_type: str,
    ) -> Sequence[ClaimedGenerationEvent]: ...

    def load_reconciliation_job(self, job_id: str) -> ReconciliationJob: ...
    def record_provider_observation(
        self, event: ClaimedGenerationEvent, status: ProviderStatus,
    ) -> None: ...
    def acknowledge(self, event: ClaimedGenerationEvent) -> None: ...
    def retry_reconciliation(
        self, event: ClaimedGenerationEvent, *, delay_seconds: int,
        reason_code: str,
    ) -> None: ...


class ReconciliationAdapterResolver(Protocol):
    def resolve(self, provider: str, model: str) -> GenerationProviderAdapter: ...


@dataclass(frozen=True, slots=True)
class ReconciliationBatchResult:
    claimed: int = 0
    terminal_observations: int = 0
    still_running: int = 0
    unknown: int = 0


class GenerationReconciliationWorker:
    """Poll saved provider job IDs only; no submit, capture, or release operations."""

    EVENT_TYPE = "generation.reconcile"

    def __init__(
        self, repository: ReconciliationRepository,
        providers: ReconciliationAdapterResolver, *, worker_id: str,
        batch_size: int = 5, lease_seconds: int = 60,
        retry_delay_seconds: int = 60, allow_expired_reclaim: bool = False,
    ) -> None:
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 128:
            raise ValueError("worker_id is required and must be at most 128 characters")
        for name, value, low, high in (
            ("batch_size", batch_size, 1, 50),
            ("lease_seconds", lease_seconds, 10, 900),
            ("retry_delay_seconds", retry_delay_seconds, 1, 3600),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise ValueError(f"{name} is outside the supported range")
        if not isinstance(allow_expired_reclaim, bool):
            raise ValueError("allow_expired_reclaim must be boolean")
        self._repo, self._providers, self._worker_id = repository, providers, worker_id
        self._batch_size, self._lease_seconds = batch_size, lease_seconds
        self._retry_delay, self._reclaim = retry_delay_seconds, allow_expired_reclaim

    def run_once(self) -> ReconciliationBatchResult:
        events = self._repo.claim(
            worker_id=self._worker_id, limit=self._batch_size,
            lease_seconds=self._lease_seconds,
            allow_expired_reclaim=self._reclaim, event_type=self.EVENT_TYPE,
        )
        terminal = running = unknown = 0
        for event in events:
            if event.event_type != self.EVENT_TYPE:
                raise RuntimeError("repository returned a non-reconciliation event")
            job = self._repo.load_reconciliation_job(event.job_id)
            if job.job_id != event.job_id:
                raise RuntimeError("repository returned a mismatched job")
            adapter = self._providers.resolve(job.provider, job.model)
            # Status lookup is the only provider operation in this worker.
            observation = adapter.get_status(job.provider_job_id)
            if not isinstance(observation, ProviderStatus):
                raise RuntimeError("provider returned an invalid status observation")
            if observation.status in (ProviderJobStatus.RUNNING, ProviderJobStatus.ACCEPTED):
                self._repo.record_provider_observation(event, observation)
                self._repo.retry_reconciliation(
                    event, delay_seconds=self._retry_delay,
                    reason_code="provider_job_still_running",
                )
                running += 1
            elif observation.status is ProviderJobStatus.UNKNOWN:
                # Keep the customer hold untouched; do not resubmit or refund.
                self._repo.record_provider_observation(event, observation)
                self._repo.retry_reconciliation(
                    event, delay_seconds=self._retry_delay,
                    reason_code="provider_status_unknown",
                )
                unknown += 1
            else:
                # Terminal observation is persisted for a separate settlement
                # policy. This worker never captures/releases wallet credits.
                self._repo.record_provider_observation(event, observation)
                self._repo.acknowledge(event)
                terminal += 1
        return ReconciliationBatchResult(
            claimed=len(events), terminal_observations=terminal,
            still_running=running, unknown=unknown,
        )
