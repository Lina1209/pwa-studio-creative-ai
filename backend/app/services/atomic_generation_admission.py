"""Pure atomic-admission bundle contract for generation job + wallet hold + outbox.

This composes domain records only. A production adapter must persist all three
records and the balance mutation in one database transaction before any provider
submission is attempted.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.services.customer_tariff_wallet_bridge import (
    BoundTariffQuote, reserve_bound_tariff_quote,
)
from app.services.generation_admission_contract import (
    CustomerCreditBalance, CustomerCreditHold,
)
from app.services.generation_job_lifecycle import GenerationState
from app.services.outbox_worker_contract import OutboxIdentity, OutboxState


class AtomicGenerationAdmissionError(ValueError):
    """The job, wallet hold, and outbox event cannot be admitted consistently."""


@dataclass(frozen=True, slots=True)
class GenerationJobAdmission:
    job_id: str
    owner_id: str
    idempotency_key: str
    request_fingerprint: str
    quote_id: str
    tariff_snapshot_id: str
    tariff_snapshot_version: int
    tariff_policy_digest: str
    provider_budget_micro_usd: int
    state: GenerationState


@dataclass(frozen=True, slots=True)
class GenerationOutboxAdmission:
    identity: OutboxIdentity
    state: OutboxState


@dataclass(frozen=True, slots=True)
class AtomicGenerationAdmission:
    job: GenerationJobAdmission
    hold: CustomerCreditHold
    balance_after: CustomerCreditBalance
    outbox: GenerationOutboxAdmission


def admit_generation_atomically(
    *,
    owner_id: str,
    idempotency_key: str,
    request_fingerprint: str,
    job_id: str,
    outbox_event_key: str,
    bound_quote: BoundTariffQuote,
    balance: CustomerCreditBalance,
    now: datetime,
    existing: AtomicGenerationAdmission | None = None,
) -> tuple[AtomicGenerationAdmission, bool]:
    """Build a consistent RESERVED→QUEUED admission bundle.

    The caller must wrap lookup, balance row lock, hold/job/outbox inserts, and
    balance update in one transaction. This function alone is not a DB lock.
    """
    for label, value in (
        ("owner_id", owner_id),
        ("idempotency_key", idempotency_key),
        ("request_fingerprint", request_fingerprint),
        ("job_id", job_id),
        ("outbox_event_key", outbox_event_key),
    ):
        if not isinstance(value, str) or not value.strip():
            raise AtomicGenerationAdmissionError(f"{label} is required.")

    quote = bound_quote.customer_quote
    if quote.owner_id != owner_id or quote.request_fingerprint != request_fingerprint:
        raise AtomicGenerationAdmissionError("Tariff quote does not match owner/request.")
    if now.tzinfo is None:
        raise AtomicGenerationAdmissionError("Admission time must be timezone-aware.")

    expected_job = GenerationJobAdmission(
        job_id=job_id,
        owner_id=owner_id,
        idempotency_key=idempotency_key,
        request_fingerprint=request_fingerprint,
        quote_id=quote.quote_id,
        tariff_snapshot_id=quote.price_snapshot.snapshot_id,
        tariff_snapshot_version=quote.price_snapshot.version,
        tariff_policy_digest=quote.price_snapshot.policy_digest,
        provider_budget_micro_usd=bound_quote.provider_cost_micro_usd,
        state=GenerationState.QUEUED,
    )
    expected_outbox = GenerationOutboxAdmission(
        identity=OutboxIdentity(job_id, "generation.submit", outbox_event_key),
        state=OutboxState.PENDING,
    )

    if existing is not None:
        if existing.job != expected_job or existing.outbox != expected_outbox:
            raise AtomicGenerationAdmissionError(
                "Idempotent replay changed job identity, quote, tariff, or outbox event."
            )
        if (
            existing.hold.owner_id != owner_id
            or existing.hold.idempotency_key != idempotency_key
            or existing.hold.request_fingerprint != request_fingerprint
            or existing.hold.quote_id != quote.quote_id
            or existing.hold.price_snapshot_id != quote.price_snapshot.snapshot_id
            or existing.hold.price_snapshot_version != quote.price_snapshot.version
            or existing.hold.price_snapshot_digest != quote.price_snapshot.policy_digest
            or existing.hold.held_credits != quote.credits_to_hold
        ):
            raise AtomicGenerationAdmissionError("Existing wallet hold conflicts with replay.")
        return existing, False

    hold, balance_after, created = reserve_bound_tariff_quote(
        owner_id=owner_id,
        idempotency_key=idempotency_key,
        request_fingerprint=request_fingerprint,
        bound_quote=bound_quote,
        balance=balance,
        now=now,
    )
    if not created:
        raise AtomicGenerationAdmissionError(
            "A wallet hold exists without its matching atomic job/outbox bundle."
        )
    return AtomicGenerationAdmission(
        job=expected_job,
        hold=hold,
        balance_after=balance_after,
        outbox=expected_outbox,
    ), True
