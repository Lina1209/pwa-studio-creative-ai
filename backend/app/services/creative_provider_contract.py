"""Provider-neutral creative workflow contracts and a deterministic offline adapter.

This module is deliberately isolated: it performs no network I/O, database writes,
wallet mutations, storage uploads, or calls to any external model provider.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_CEILING
from hashlib import sha256
import json
from threading import RLock
from typing import Protocol
from uuid import uuid4


class WorkflowRejected(ValueError):
    """Raised when a workflow cannot be safely quoted or submitted."""


@dataclass(frozen=True)
class OwnedAsset:
    asset_id: str
    owner_id: str
    media_type: str
    category: str


@dataclass(frozen=True)
class CharacterSelection:
    character_id: str
    owner_id: str
    reference_asset_id: str


@dataclass(frozen=True)
class CreativeRequest:
    owner_id: str
    character: CharacterSelection
    reference_asset: OwnedAsset
    background_asset: OwnedAsset
    narration_asset: OwnedAsset | None = None
    narration_text: str = ""
    output_format: str = "9:16"
    # User-created narration only. Kati's conversational voice is not assignable.
    voice_profile_id: str | None = None
    idempotency_key: str = ""

    def fingerprint(self) -> str:
        payload = {
            "owner_id": self.owner_id,
            "character_id": self.character.character_id,
            "reference_asset_id": self.reference_asset.asset_id,
            "background_asset_id": self.background_asset.asset_id,
            "narration_asset_id": self.narration_asset.asset_id if self.narration_asset else None,
            "narration_text": self.narration_text.strip(),
            "output_format": self.output_format,
            "voice_profile_id": self.voice_profile_id,
        }
        return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@dataclass(frozen=True)
class ProviderQuote:
    quote_id: str
    provider: str
    model: str
    amount_usd: Decimal
    currency: str
    verified: bool
    expires_at: datetime
    price_source: str
    request_fingerprint: str


@dataclass
class CreativeJob:
    job_id: str
    owner_id: str
    idempotency_key: str
    request_fingerprint: str
    status: str
    reserved_credits: int
    provider: str
    model: str
    output_asset: dict | None = None


class CreativeProvider(Protocol):
    provider_name: str

    def quote(self, request: CreativeRequest) -> ProviderQuote: ...
    def submit(self, request: CreativeRequest, quote: ProviderQuote) -> dict: ...


class MockCreativeProvider:
    """Predictable local-only adapter. Never contacts a real provider."""

    provider_name = "offline-mock"

    def quote(self, request: CreativeRequest) -> ProviderQuote:
        # Fixed simulation value; explicitly not a user-facing/live price.
        return ProviderQuote(
            quote_id="mock-" + uuid4().hex,
            provider=self.provider_name,
            model="mock-talking-avatar-v1",
            amount_usd=Decimal("0.00"),
            currency="USD",
            verified=True,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
            price_source="offline_test_fixture",
            request_fingerprint=request.fingerprint(),
        )

    def submit(self, request: CreativeRequest, quote: ProviderQuote) -> dict:
        return {
            "provider_request_id": "mock-request-" + uuid4().hex,
            "status": "completed",
            "output": {
                "file_name": "mock-creative-preview.mp4",
                "file_type": "video/mp4",
                "metadata": {
                    "category": "video",
                    "generation_mode": "offline_mock",
                    "character_id": request.character.character_id,
                    "background_asset_id": request.background_asset.asset_id,
                    "provider": self.provider_name,
                    "model": quote.model,
                    "not_real_generation": True,
                },
            },
        }


@dataclass
class OfflineWallet:
    """In-memory test ledger only; never connected to a real user balance."""

    balance_by_owner: dict[str, int] = field(default_factory=dict)
    reservations: dict[str, tuple[str, int]] = field(default_factory=dict)
    _lock: RLock = field(default_factory=RLock, init=False, repr=False, compare=False)

    def reserve(self, owner_id: str, reservation_id: str, credits: int) -> None:
        with self._lock:
            balance = self.balance_by_owner.get(owner_id, 0)
            if credits < 0 or balance < credits:
                raise WorkflowRejected("Insufficient mock credits.")
            if reservation_id in self.reservations:
                raise WorkflowRejected("Reservation already exists.")
            self.balance_by_owner[owner_id] = balance - credits
            self.reservations[reservation_id] = (owner_id, credits)

    def release(self, owner_id: str, reservation_id: str) -> int:
        """Return a reservation to the in-memory test balance exactly once."""
        with self._lock:
            reservation = self.reservations.get(reservation_id)
            if reservation is None:
                return 0
            reservation_owner, credits = reservation
            if reservation_owner != owner_id:
                raise WorkflowRejected("Reservation belongs to a different owner.")
            del self.reservations[reservation_id]
            self.balance_by_owner[owner_id] = self.balance_by_owner.get(owner_id, 0) + credits
            return credits


class MockCreativeWorkflow:
    """Runs the full character → voice → set → quote → reserve → mock job path."""

    def __init__(self, provider: CreativeProvider | None = None, wallet: OfflineWallet | None = None):
        self.provider = provider or MockCreativeProvider()
        self.wallet = wallet or OfflineWallet()
        self.jobs_by_key: dict[tuple[str, str], CreativeJob] = {}
        self.fingerprints_by_key: dict[tuple[str, str], str] = {}
        self.used_quote_ids: set[str] = set()
        self._submit_lock = RLock()

    @staticmethod
    def _validate(request: CreativeRequest) -> None:
        if not request.owner_id or not request.idempotency_key:
            raise WorkflowRejected("Owner and idempotency key are required.")
        if request.character.owner_id != request.owner_id:
            raise WorkflowRejected("Character does not belong to the authenticated owner.")
        for asset in (request.reference_asset, request.background_asset):
            if asset.owner_id != request.owner_id:
                raise WorkflowRejected("Selected media asset does not belong to the authenticated owner.")
        if request.reference_asset.asset_id != request.character.reference_asset_id:
            raise WorkflowRejected("Character reference asset mismatch.")
        if request.reference_asset.media_type != "image":
            raise WorkflowRejected("Character reference must be an image.")
        if request.background_asset.category != "background":
            raise WorkflowRejected("A background/set asset is required.")
        if request.background_asset.media_type not in {"image", "video"}:
            raise WorkflowRejected("A background/set asset must be an image or video.")
        if request.narration_asset:
            if request.narration_asset.owner_id != request.owner_id:
                raise WorkflowRejected("Narration asset does not belong to the authenticated owner.")
            if request.narration_asset.media_type != "audio":
                raise WorkflowRejected("Narration asset must be an audio file.")
        if request.output_format not in {"9:16", "16:9", "1:1"}:
            raise WorkflowRejected("Unsupported output format.")
        if request.voice_profile_id and request.voice_profile_id.lower().startswith("kati"):
            raise WorkflowRejected("Kati's conversational voice is not available for creative voice assignment.")

    def quote(self, request: CreativeRequest) -> ProviderQuote:
        self._validate(request)
        quote = self.provider.quote(request)
        if (
            not quote.verified
            or quote.currency != "USD"
            or not isinstance(quote.amount_usd, Decimal)
            or not quote.amount_usd.is_finite()
            or quote.amount_usd < 0
        ):
            raise WorkflowRejected("Unverified or invalid provider quote; generation is blocked.")
        if quote.expires_at.tzinfo is None or quote.expires_at <= datetime.now(timezone.utc):
            raise WorkflowRejected("Provider quote is expired or has an invalid expiry.")
        if not quote.price_source:
            raise WorkflowRejected("Quote provenance is required.")
        return quote

    def submit(self, request: CreativeRequest, quote: ProviderQuote) -> CreativeJob:
        # The in-memory prototype serializes idempotency, quote consumption, and
        # reservation. Production must enforce these invariants transactionally
        # with durable records and database uniqueness/locking.
        with self._submit_lock:
            self._validate(request)
            key = (request.owner_id, request.idempotency_key)
            fingerprint = request.fingerprint()
            previous = self.jobs_by_key.get(key)
            if previous:
                if self.fingerprints_by_key[key] != fingerprint:
                    raise WorkflowRejected("Idempotency key was already used for a different request.")
                return previous
            if not quote.verified or quote.expires_at.tzinfo is None or quote.expires_at <= datetime.now(timezone.utc):
                raise WorkflowRejected("A fresh verified quote is required before reservation.")
            if (
                quote.currency != "USD"
                or not isinstance(quote.amount_usd, Decimal)
                or not quote.amount_usd.is_finite()
                or quote.amount_usd < 0
            ):
                raise WorkflowRejected("Unsupported or invalid quote.")
            if not quote.quote_id or not quote.provider or not quote.model or not quote.price_source:
                raise WorkflowRejected("Quote identity, model, and price provenance are required.")
            if quote.request_fingerprint != fingerprint:
                raise WorkflowRejected("Quote does not match this creative request.")
            if quote.quote_id in self.used_quote_ids:
                raise WorkflowRejected("Provider quote has already been consumed.")
            # Reject non-mock adapters before touching even the in-memory ledger.
            if not isinstance(self.provider, MockCreativeProvider):
                raise WorkflowRejected("This isolated workflow accepts only the offline mock adapter.")
            if quote.provider != self.provider.provider_name:
                raise WorkflowRejected("Quote provider does not match the selected adapter.")
            credits = int((quote.amount_usd / Decimal("0.01")).to_integral_value(rounding=ROUND_CEILING))
            job_id = str(uuid4())
            self.wallet.reserve(request.owner_id, job_id, credits)
            # Consume the quote before provider submission. A failed provider
            # call requires a fresh quote for retry; an old quote is never reusable.
            self.used_quote_ids.add(quote.quote_id)
            try:
                result = self.provider.submit(request, quote)
                if not isinstance(result, dict):
                    raise WorkflowRejected("Mock provider returned an invalid result.")
                output = result.get("output")
                if result.get("status") != "completed" or not isinstance(output, dict):
                    raise WorkflowRejected("Mock provider did not return a completed output.")
            except Exception:
                # Only the isolated in-memory prototype can safely roll back this way.
                # Production needs durable reservation states and reconciliation.
                self.wallet.release(request.owner_id, job_id)
                raise
            job = CreativeJob(
                job_id=job_id,
                owner_id=request.owner_id,
                idempotency_key=request.idempotency_key,
                request_fingerprint=fingerprint,
                status="completed_mock",
                reserved_credits=credits,
                provider=quote.provider,
                model=quote.model,
                output_asset=output,
            )
            self.jobs_by_key[key] = job
            self.fingerprints_by_key[key] = fingerprint
            return job
