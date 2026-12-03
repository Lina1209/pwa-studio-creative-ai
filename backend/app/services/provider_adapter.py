"""Provider adapter interface shared by future modality-specific integrations.

Implementations must keep credentials server-side and must be invoked only by a
durable worker after admission. This module contains no concrete network client.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Mapping, Protocol

from app.services.provider_contract import Modality, UsageMeasurement


class ProviderAdapterError(RuntimeError):
    """Safe, normalized provider failure."""


class ProviderNotSubmittedRetryable(ProviderAdapterError):
    """A transient failure proven to have happened before provider acceptance."""


class ProviderOutcomeUnknown(ProviderAdapterError):
    """Submission may have reached the provider; reconcile before retry/refund."""


class ProviderJobStatus(str, Enum):
    ACCEPTED = "accepted"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class ProviderRequest:
    request_id: str
    modality: Modality
    model: str
    prompt: str
    parameters: Mapping[str, object]

    def __post_init__(self) -> None:
        for name in ("request_id", "model"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or value != value.strip():
                raise ValueError(f"{name} must be a non-empty trimmed string")
        if not isinstance(self.modality, Modality):
            raise ValueError("modality must be supported")
        if not isinstance(self.prompt, str) or not self.prompt.strip():
            raise ValueError("prompt is required")


@dataclass(frozen=True, slots=True)
class ProviderSubmission:
    provider_job_id: str
    status: ProviderJobStatus

    def __post_init__(self) -> None:
        if not isinstance(self.provider_job_id, str) or not self.provider_job_id.strip():
            raise ValueError("provider_job_id is required")
        if not isinstance(self.status, ProviderJobStatus):
            raise ValueError("status must be normalized")


@dataclass(frozen=True, slots=True)
class ProviderStatus:
    status: ProviderJobStatus
    usage: UsageMeasurement | None = None
    safe_error_code: str | None = None


@dataclass(frozen=True, slots=True)
class ProviderOutput:
    content: bytes
    mime_type: str
    filename: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.content, bytes) or not self.content:
            raise ValueError("provider output must contain non-empty bytes")
        if not isinstance(self.mime_type, str) or "/" not in self.mime_type:
            raise ValueError("provider output MIME type is required")


class GenerationProviderAdapter(Protocol):
    """Minimal worker-facing contract; no provider URL or credential crosses it."""

    def submit(
        self,
        request: ProviderRequest,
        *,
        idempotency_key: str,
    ) -> ProviderSubmission:
        """Submit once; raise ProviderOutcomeUnknown if the result is ambiguous."""

    def get_status(self, provider_job_id: str) -> ProviderStatus:
        """Reconcile provider state without creating a second job."""

    def cancel(self, provider_job_id: str) -> ProviderStatus:
        """Return normalized cancellation status; cancellation may be unsupported."""

    def collect(self, provider_job_id: str) -> ProviderOutput:
        """Return bytes for server-side signature/size validation and private storage."""
