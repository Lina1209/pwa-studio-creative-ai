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



class CustomerCreditError(ValueError):
    """Unsafe customer-credit quote or ledger transition."""


@dataclass(frozen=True)
class CustomerPriceSnapshot:
    snapshot_id: str
    version: int
    currency: str
    policy_digest: str

    def __post_init__(self):
        if not self.snapshot_id or not self.policy_digest:
            raise CustomerCreditError("Price snapshot identity is required.")
        if type(self.version) is not int or self.version < 1:
            raise CustomerCreditError("Price snapshot version must be positive.")
        if self.currency != "CREDIT":
            raise CustomerCreditError("Customer tariff unit must be CREDIT.")


@dataclass(frozen=True)
class CustomerCreditQuote:
    quote_id: str
    owner_id: str
    request_fingerprint: str
    price_snapshot: CustomerPriceSnapshot
    credits_to_hold: int
    expires_at: datetime

    def __post_init__(self):
        if not all((self.quote_id, self.owner_id, self.request_fingerprint)):
            raise CustomerCreditError("Quote identity is incomplete.")
        if type(self.credits_to_hold) is not int or self.credits_to_hold < 0:
            raise CustomerCreditError("Quoted credits must be a non-negative integer.")
        if self.expires_at.tzinfo is None:
            raise CustomerCreditError("Quote expiry must be timezone-aware.")


@dataclass(frozen=True)
class CustomerCreditBalance:
    available: int
    held: int
    captured: int

    def __post_init__(self):
        for value in (self.available, self.held, self.captured):
            if type(value) is not int or value < 0:
                raise CustomerCreditError("Credit balances must be non-negative integers.")


@dataclass(frozen=True)
class CustomerCreditHold:
    owner_id: str
    idempotency_key: str
    request_fingerprint: str
    quote_id: str
    price_snapshot_id: str
    price_snapshot_version: int
    held_credits: int
    captured_credits: int = 0
    state: HoldState = HoldState.HELD
    price_snapshot_digest: str = ""

    def __post_init__(self):
        if not all((self.owner_id, self.idempotency_key, self.request_fingerprint,
                    self.quote_id, self.price_snapshot_id)):
            raise CustomerCreditError("Credit hold identity is incomplete.")
        if type(self.price_snapshot_version) is not int or self.price_snapshot_version < 1:
            raise CustomerCreditError("Tariff snapshot version must be positive.")
        if type(self.held_credits) is not int or self.held_credits < 0:
            raise CustomerCreditError("Held credits must be a non-negative integer.")
        if type(self.captured_credits) is not int or not 0 <= self.captured_credits <= self.held_credits:
            raise CustomerCreditError("Captured credits must not exceed the hold.")
        if not isinstance(self.price_snapshot_digest, str) or not self.price_snapshot_digest:
            raise CustomerCreditError("Immutable price snapshot digest is required.")


def reserve_customer_credits(*, owner_id: str, idempotency_key: str,
                             request_fingerprint_value: str,
                             quote: CustomerCreditQuote,
                             balance: CustomerCreditBalance, now: datetime,
                             existing: CustomerCreditHold | None = None
                             ) -> tuple[CustomerCreditHold, CustomerCreditBalance, bool]:
    """Caller must lock the ledger and idempotency record in one DB transaction."""
    if not all((owner_id, idempotency_key, request_fingerprint_value)):
        raise CustomerCreditError("Owner, idempotency key and fingerprint are required.")
    if len(idempotency_key) > 200 or now.tzinfo is None:
        raise CustomerCreditError("Invalid idempotency key or current timestamp.")
    if existing is not None:
        identity = (existing.owner_id, existing.idempotency_key, existing.request_fingerprint)
        expected = (owner_id, idempotency_key, request_fingerprint_value)
        if identity != expected:
            raise CustomerCreditError("Idempotency key conflicts with an existing hold.")
        if (existing.quote_id != quote.quote_id
                or existing.price_snapshot_id != quote.price_snapshot.snapshot_id
                or existing.price_snapshot_version != quote.price_snapshot.version
                or existing.price_snapshot_digest != quote.price_snapshot.policy_digest
                or existing.held_credits != quote.credits_to_hold):
            raise CustomerCreditError("Replay changed quote or immutable tariff snapshot.")
        return existing, balance, False
    if quote.owner_id != owner_id or quote.request_fingerprint != request_fingerprint_value:
        raise CustomerCreditError("Quote does not match owner and request.")
    if quote.expires_at <= now:
        raise CustomerCreditError("Credit quote has expired.")
    if balance.available < quote.credits_to_hold:
        raise CustomerCreditError("Insufficient available credits.")
    hold = CustomerCreditHold(
        owner_id, idempotency_key, request_fingerprint_value, quote.quote_id,
        quote.price_snapshot.snapshot_id, quote.price_snapshot.version,
        quote.credits_to_hold, price_snapshot_digest=quote.price_snapshot.policy_digest,
    )
    next_balance = CustomerCreditBalance(
        balance.available - quote.credits_to_hold,
        balance.held + quote.credits_to_hold, balance.captured,
    )
    return hold, next_balance, True


def capture_customer_credits(hold: CustomerCreditHold,
                             balance: CustomerCreditBalance,
                             actual_credits: int
                             ) -> tuple[CustomerCreditHold, CustomerCreditBalance]:
    """Capture actual customer tariff units and release the unused hold."""
    if type(actual_credits) is not int or actual_credits < 0:
        raise CustomerCreditError("Actual credits must be a non-negative integer.")
    if hold.state == HoldState.CAPTURED:
        if hold.captured_credits != actual_credits:
            raise CustomerCreditError("Conflicting capture replay.")
        return hold, balance
    if hold.state != HoldState.HELD or actual_credits > hold.held_credits:
        raise CustomerCreditError("Capture exceeds active hold or hold is not active.")
    if balance.held < hold.held_credits:
        raise CustomerCreditError("Ledger held balance is insufficient.")
    released = hold.held_credits - actual_credits
    captured = CustomerCreditHold(
        hold.owner_id, hold.idempotency_key, hold.request_fingerprint,
        hold.quote_id, hold.price_snapshot_id, hold.price_snapshot_version,
        hold.held_credits, actual_credits, HoldState.CAPTURED,
        hold.price_snapshot_digest,
    )
    updated = CustomerCreditBalance(
        balance.available + released, balance.held - hold.held_credits,
        balance.captured + actual_credits,
    )
    return captured, updated


def release_customer_credits(hold: CustomerCreditHold,
                             balance: CustomerCreditBalance
                             ) -> tuple[CustomerCreditHold, CustomerCreditBalance]:
    """Release only a proven preflight failure; UNKNOWN outcomes must keep the hold."""
    if hold.state == HoldState.RELEASED:
        return hold, balance
    if hold.state != HoldState.HELD:
        raise CustomerCreditError("Only an active hold can be released.")
    if balance.held < hold.held_credits:
        raise CustomerCreditError("Ledger held balance is insufficient.")
    released = CustomerCreditHold(
        hold.owner_id, hold.idempotency_key, hold.request_fingerprint,
        hold.quote_id, hold.price_snapshot_id, hold.price_snapshot_version,
        hold.held_credits, 0, HoldState.RELEASED,
        hold.price_snapshot_digest,
    )
    updated = CustomerCreditBalance(
        balance.available + hold.held_credits, balance.held - hold.held_credits,
        balance.captured,
    )
    return released, updated
