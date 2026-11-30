"""Provider-free domain contract for generation admission.

This module deliberately does not persist data or call providers. A production
repository must execute the same checks and all reservations in one database
transaction protected by unique constraints and row locks.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum
import hashlib
import json


class AdmissionError(ValueError):
    """A generation request cannot be safely admitted."""


class JobState(str, Enum):
    ADMITTED = "admitted"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    UNKNOWN = "unknown"
    RECONCILING = "reconciling"


class HoldState(str, Enum):
    NONE = "none"
    HELD = "held"
    CAPTURED = "captured"
    RELEASED = "released"


@dataclass(frozen=True)
class RequestIdentity:
    owner_id: str
    idempotency_key: str
    request_fingerprint: str


@dataclass(frozen=True)
class Quote:
    quote_id: str
    owner_id: str
    request_fingerprint: str
    expires_at: datetime
    credits_to_hold: int
    provider_budget_usd_micros: int


@dataclass(frozen=True)
class ExistingAdmission:
    identity: RequestIdentity
    job_id: str


@dataclass(frozen=True)
class AdmissionDecision:
    replay_job_id: str | None
    credits_to_hold: int
    provider_budget_usd_micros: int


_ALLOWED_TRANSITIONS = {
    JobState.ADMITTED: {JobState.RUNNING, JobState.FAILED},
    JobState.RUNNING: {
        JobState.SUCCEEDED,
        JobState.FAILED,
        JobState.UNKNOWN,
    },
    JobState.UNKNOWN: {JobState.RECONCILING},
    JobState.RECONCILING: {
        JobState.SUCCEEDED,
        JobState.FAILED,
        JobState.UNKNOWN,
    },
    JobState.SUCCEEDED: set(),
    JobState.FAILED: set(),
}


def request_fingerprint(kind: str, prompt: str, parameters: dict, reference_ids: list[str]) -> str:
    """Stable hash of all billable/output-affecting request inputs."""
    if not kind.strip() or not prompt.strip():
        raise AdmissionError("Generation kind and prompt are required.")
    canonical = json.dumps(
        {
            "kind": kind.strip().lower(),
            "prompt": prompt,
            "parameters": parameters,
            "reference_ids": sorted(reference_ids),
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_admission(
    identity: RequestIdentity,
    quote: Quote,
    *,
    now: datetime,
    existing: ExistingAdmission | None = None,
) -> AdmissionDecision:
    """Validate admission semantics; caller must run this inside an atomic transaction."""
    if not identity.owner_id or not identity.idempotency_key or not identity.request_fingerprint:
        raise AdmissionError("Owner, idempotency key and request fingerprint are required.")
    if len(identity.idempotency_key) > 200:
        raise AdmissionError("Idempotency key is too long.")

    if existing is not None:
        if existing.identity.owner_id != identity.owner_id:
            raise AdmissionError("Idempotency record belongs to another owner.")
        if existing.identity.idempotency_key != identity.idempotency_key:
            raise AdmissionError("Existing admission does not match the idempotency key.")
        if existing.identity.request_fingerprint != identity.request_fingerprint:
            raise AdmissionError("Idempotency key was already used for a different request.")
        return AdmissionDecision(
            replay_job_id=existing.job_id,
            credits_to_hold=0,
            provider_budget_usd_micros=0,
        )

    if quote.owner_id != identity.owner_id:
        raise AdmissionError("Quote belongs to another owner.")
    if quote.request_fingerprint != identity.request_fingerprint:
        raise AdmissionError("Quote does not match the generation request.")
    if now.tzinfo is None or quote.expires_at.tzinfo is None:
        raise AdmissionError("Admission timestamps must be timezone-aware.")
    if quote.expires_at <= now:
        raise AdmissionError("Quote has expired; request a fresh estimate.")
    if quote.credits_to_hold < 0 or quote.provider_budget_usd_micros < 0:
        raise AdmissionError("Admission reservations cannot be negative.")
    if not quote.quote_id:
        raise AdmissionError("A quote identifier is required.")

    return AdmissionDecision(
        replay_job_id=None,
        credits_to_hold=quote.credits_to_hold,
        provider_budget_usd_micros=quote.provider_budget_usd_micros,
    )


def validate_job_transition(current: JobState, target: JobState) -> None:
    if target not in _ALLOWED_TRANSITIONS[current]:
        raise AdmissionError(f"Invalid generation job transition: {current.value} -> {target.value}.")


def required_hold_state(job_state: JobState) -> HoldState:
    """Unknown provider outcome keeps the hold; only terminal evidence settles it."""
    if job_state in {JobState.ADMITTED, JobState.RUNNING, JobState.UNKNOWN, JobState.RECONCILING}:
        return HoldState.HELD
    if job_state == JobState.SUCCEEDED:
        return HoldState.CAPTURED
    return HoldState.RELEASED
