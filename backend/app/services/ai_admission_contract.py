"""Provider-independent contract for atomic AI quota admission.

This module deliberately contains no database, network, or provider integration.
Callers must obtain an admitted decision before invoking a paid provider.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from hashlib import sha256
import json
import math
import unicodedata
from typing import Any, Protocol


class AdmissionError(ValueError):
    """Base class for invalid admission requests."""


class AdmissionRejected(AdmissionError):
    """The request is valid but one or more limits were exhausted."""


class AdmissionUnavailable(RuntimeError):
    """Admission could not be authoritatively checked; callers must fail closed."""


def _normalize_payload(value: Any) -> Any:
    """Normalize JSON-compatible payload data before hashing."""
    if isinstance(value, str):
        return unicodedata.normalize("NFC", value)
    if isinstance(value, list):
        return [_normalize_payload(item) for item in value]
    if isinstance(value, tuple):
        return [_normalize_payload(item) for item in value]
    if isinstance(value, dict):
        normalized = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise AdmissionError("payload object keys must be strings")
            normalized_key = unicodedata.normalize("NFC", key)
            if normalized_key in normalized:
                raise AdmissionError("payload contains duplicate keys after Unicode normalization")
            normalized[normalized_key] = _normalize_payload(item)
        return normalized
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float) and math.isfinite(value):
        return value
    raise AdmissionError("payload must contain only finite JSON-compatible values")


def fingerprint_payload(payload: Any) -> str:
    """Return a deterministic SHA-256 digest without retaining raw payload text."""
    try:
        canonical = json.dumps(
            _normalize_payload(payload),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise AdmissionError("payload must be JSON serializable") from exc
    return sha256(canonical.encode("utf-8")).hexdigest()


class AdmissionStatus(str, Enum):
    ADMITTED = "admitted"
    REJECTED = "rejected"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class AdmissionRequest:
    user_id: str
    request_id: str
    operation: str
    units: int = 1
    payload_fingerprint: str | None = None

    def __post_init__(self) -> None:
        for field_name, value, max_length in (
            ("user_id", self.user_id, 256),
            ("request_id", self.request_id, 128),
            ("operation", self.operation, 96),
        ):
            if not isinstance(value, str) or not value.strip():
                raise AdmissionError(f"{field_name} is required")
            if len(value) > max_length:
                raise AdmissionError(f"{field_name} exceeds {max_length} characters")
            if value != value.strip():
                raise AdmissionError(f"{field_name} must not contain surrounding whitespace")
        if isinstance(self.units, bool) or not isinstance(self.units, int) or self.units < 1:
            raise AdmissionError("units must be a positive integer")
        if self.payload_fingerprint is not None:
            if not isinstance(self.payload_fingerprint, str) or len(self.payload_fingerprint) != 64:
                raise AdmissionError("payload_fingerprint must be a SHA-256 hex digest")
            try:
                int(self.payload_fingerprint, 16)
            except ValueError as exc:
                raise AdmissionError("payload_fingerprint must be a SHA-256 hex digest") from exc

    @property
    def idempotency_key(self) -> str:
        """Stable opaque key for retries of the same user/request/operation tuple."""
        material = "\x1f".join(("pwa-ai-admission-v1", self.user_id, self.operation, self.request_id))
        return sha256(material.encode("utf-8")).hexdigest()

    @property
    def reservation_fingerprint(self) -> str:
        """Bind identity to immutable payload digest and requested units."""
        material = json.dumps(
            {
                "version": 1,
                "idempotency_key": self.idempotency_key,
                "units": self.units,
                "payload_fingerprint": self.payload_fingerprint,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return sha256(material.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class AdmissionDecision:
    status: AdmissionStatus
    reservation_id: str | None = None
    reason_code: str | None = None
    retry_after_seconds: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, AdmissionStatus):
            raise AdmissionError("status must be a valid AdmissionStatus")
        if self.status is AdmissionStatus.ADMITTED and self.reason_code is not None:
            raise AdmissionError("an admitted decision cannot include a rejection reason")
        if self.retry_after_seconds is not None and self.retry_after_seconds < 0:
            raise AdmissionError("retry_after_seconds cannot be negative")


class AdmissionAdapter(Protocol):
    """Atomic reservation boundary implemented by a future persistence adapter."""

    def reserve(self, request: AdmissionRequest) -> AdmissionDecision:
        """Return admitted/rejected/unavailable without invoking any provider."""
        ...


class DisabledAdmissionAdapter:
    """Safe default until an atomic backend has been implemented and enabled."""

    def reserve(self, request: AdmissionRequest) -> AdmissionDecision:
        # Validate the request even when the feature is disabled.
        if not isinstance(request, AdmissionRequest):
            raise AdmissionError("request must be an AdmissionRequest")
        return AdmissionDecision(
            status=AdmissionStatus.UNAVAILABLE,
            reason_code="admission_not_configured",
        )


def require_admission(adapter: AdmissionAdapter, request: AdmissionRequest) -> AdmissionDecision:
    """Normalize adapter outcomes and fail closed unless the request is admitted."""
    decision = adapter.reserve(request)
    if not isinstance(decision, AdmissionDecision):
        raise AdmissionUnavailable("admission adapter returned an invalid decision")
    if decision.status is AdmissionStatus.REJECTED:
        raise AdmissionRejected(decision.reason_code or "quota_exhausted")
    if decision.status is AdmissionStatus.UNAVAILABLE:
        raise AdmissionUnavailable(decision.reason_code or "admission_unavailable")
    return decision
