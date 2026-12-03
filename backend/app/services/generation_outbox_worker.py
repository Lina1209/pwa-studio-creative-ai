"""Fail-closed orchestration for durable generation outbox submit events.

This is an injected worker boundary, not a running scheduler or a persistence
adapter. It never logs prompts, provider responses, credentials, or raw errors.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence

from app.services.outbox_worker_contract import OutboxLease
from app.services.provider_adapter import (
    GenerationProviderAdapter,
    ProviderAdapterError,
    ProviderJobStatus,
    ProviderNotSubmittedRetryable,
    ProviderOutcomeUnknown,
    ProviderRequest,
)
from app.services.provider_contract import ProviderRegistry, ProviderUnavailable


@dataclass(frozen=True, slots=True)
class ClaimedGenerationEvent:
    outbox_id: str
    job_id: str
    event_type: str
    lease: OutboxLease

    def __post_init__(self) -> None:
        for field in ("outbox_id", "job_id", "event_type"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} is required")
        if not isinstance(self.lease, OutboxLease):
            raise ValueError("a valid worker lease is required")


@dataclass(frozen=True, slots=True)
class GenerationJobEnvelope:
    job_id: str
    provider: str
    model: str
    request: ProviderRequest

    def __post_init__(self) -> None:
        if not self.job_id or not self.provider or not self.model:
            raise ValueError("job and provider identity are required")
        if not isinstance(self.request, ProviderRequest):
            raise ValueError("provider request is required")


class GenerationOutboxRepository(Protocol):
    """Persistence port. Implementations must enforce lease fencing in every write."""

    def claim(
        self, *, worker_id: str, limit: int, lease_seconds: int,
        allow_expired_reclaim: bool, event_type: str,
    ) -> Sequence[ClaimedGenerationEvent]: ...

    def load_job(self, job_id: str) -> GenerationJobEnvelope: ...

    def mark_submitting(self, event: ClaimedGenerationEvent) -> None: ...

    def record_submission(
        self, event: ClaimedGenerationEvent, provider_job_id: str,
        status: ProviderJobStatus,
    ) -> None: ...

    def acknowledge(self, event: ClaimedGenerationEvent) -> None: ...

    def retry(
        self, event: ClaimedGenerationEvent, *, failure_class: str,
        delay_seconds: int, max_attempts: int,
    ) -> None: ...

    def mark_unknown(
        self, event: ClaimedGenerationEvent, *, reason_code: str,
    ) -> None: ...

    def fail_before_submit(
        self, event: ClaimedGenerationEvent, *, reason_code: str,
    ) -> None: ...


class ProviderAdapterResolver(Protocol):
    def resolve(self, provider: str, model: str) -> GenerationProviderAdapter: ...


@dataclass(frozen=True, slots=True)
class WorkerBatchResult:
    claimed: int = 0
    delivered: int = 0
    retried: int = 0
    unknown: int = 0
    failed_before_submit: int = 0


class RegistryProviderAdapterResolver:
    """Resolve only explicitly enabled provider/model pairs."""

    def __init__(
        self,
        registry: ProviderRegistry,
        adapters: dict[tuple[str, str], GenerationProviderAdapter],
    ) -> None:
        self._registry = registry
        self._adapters = dict(adapters)

    def resolve(self, provider: str, model: str) -> GenerationProviderAdapter:
        metadata = self._registry.resolve(provider, model)
        if not metadata.supports_idempotency:
            raise ProviderUnavailable("provider_idempotency_not_supported")
        if not metadata.asynchronous or not metadata.supports_status_lookup:
            raise ProviderUnavailable("provider_reconciliation_not_supported")
        adapter = self._adapters.get((provider, model))
        if adapter is None:
            raise ProviderUnavailable("provider_adapter_not_configured")
        return adapter


class GenerationOutboxWorker:
    """Process one bounded batch of submit events; reconciliation is a separate worker."""

    SUBMIT_EVENT = "generation.submit"

    def __init__(
        self,
        repository: GenerationOutboxRepository,
        providers: ProviderAdapterResolver,
        *,
        worker_id: str,
        batch_size: int = 5,
        lease_seconds: int = 60,
        retry_delay_seconds: int = 30,
        max_attempts: int = 5,
        allow_expired_reclaim: bool = False,
    ) -> None:
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 128:
            raise ValueError("worker_id must be a non-empty string up to 128 characters")
        for name, value, minimum, maximum in (
            ("batch_size", batch_size, 1, 50),
            ("lease_seconds", lease_seconds, 10, 900),
            ("retry_delay_seconds", retry_delay_seconds, 1, 3600),
            ("max_attempts", max_attempts, 1, 20),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
                raise ValueError(f"{name} is outside the supported range")
        if not isinstance(allow_expired_reclaim, bool):
            raise ValueError("allow_expired_reclaim must be boolean")
        self._repository = repository
        self._providers = providers
        self._worker_id = worker_id
        self._batch_size = batch_size
        self._lease_seconds = lease_seconds
        self._retry_delay_seconds = retry_delay_seconds
        self._max_attempts = max_attempts
        self._allow_expired_reclaim = allow_expired_reclaim

    def run_once(self) -> WorkerBatchResult:
        events = self._repository.claim(
            worker_id=self._worker_id,
            limit=self._batch_size,
            lease_seconds=self._lease_seconds,
            allow_expired_reclaim=self._allow_expired_reclaim,
            event_type=self.SUBMIT_EVENT,
        )
        delivered = retried = unknown = failed = 0
        for event in events:
            if event.event_type != self.SUBMIT_EVENT:
                # A repository must filter event types; fail closed if it violates the port.
                raise RuntimeError("repository returned an unsupported outbox event type")
            result = self._process_submit(event)
            delivered += result == "delivered"
            retried += result == "retried"
            unknown += result == "unknown"
            failed += result == "failed_before_submit"
        return WorkerBatchResult(
            claimed=len(events), delivered=delivered, retried=retried,
            unknown=unknown, failed_before_submit=failed,
        )

    def _process_submit(self, event: ClaimedGenerationEvent) -> str:
        job = self._repository.load_job(event.job_id)
        if job.job_id != event.job_id:
            raise RuntimeError("repository returned a mismatched generation job")
        try:
            adapter = self._providers.resolve(job.provider, job.model)
        except ProviderUnavailable:
            self._repository.fail_before_submit(event, reason_code="provider_unavailable")
            return "failed_before_submit"

        # Persist SUBMITTING before crossing the provider boundary.
        self._repository.mark_submitting(event)
        try:
            submission = adapter.submit(
                job.request, idempotency_key=event.lease.event_key,
            )
        except ProviderNotSubmittedRetryable:
            self._repository.retry(
                event, failure_class="pre_submit_transient",
                delay_seconds=self._retry_delay_seconds,
                max_attempts=self._max_attempts,
            )
            return "retried"
        except (ProviderOutcomeUnknown, ProviderAdapterError):
            # All other adapter failures are ambiguous by default. Never blind-retry.
            self._repository.mark_unknown(event, reason_code="provider_outcome_unknown")
            return "unknown"

        if submission.status is ProviderJobStatus.UNKNOWN:
            self._repository.mark_unknown(event, reason_code="provider_reported_unknown")
            return "unknown"

        # Record the provider job before acknowledging the outbox event. If this
        # persistence write fails, leave the lease unacknowledged for reconciliation.
        try:
            self._repository.record_submission(
                event, submission.provider_job_id, submission.status,
            )
            self._repository.acknowledge(event)
        except Exception:
            # A provider acceptance with an unconfirmed durable acknowledgement is
            # reconciled; never send another submit merely because persistence failed.
            self._repository.mark_unknown(
                event, reason_code="provider_accepted_persistence_unconfirmed",
            )
            return "unknown"
        return "delivered"
