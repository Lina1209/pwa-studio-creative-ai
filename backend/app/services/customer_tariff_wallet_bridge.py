"""Pure bridge from a versioned tariff quote to customer-credit holds."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json

from app.services.customer_tariff_catalog import CustomerTariffQuote, TariffSnapshot, quote_customer_tariff
from app.services.generation_admission_contract import (
    CustomerCreditBalance, CustomerCreditHold, CustomerCreditQuote,
    CustomerPriceSnapshot, reserve_customer_credits, capture_customer_credits,
    release_customer_credits,
)
from app.services.provider_contract import UsageMeasurement

MICROCREDITS_PER_CREDIT = 1_000_000

class TariffWalletBridgeError(ValueError):
    pass

@dataclass(frozen=True, slots=True)
class BoundTariffQuote:
    provider_cost_micro_usd: int
    customer_quote: CustomerCreditQuote
    tariff_quote: CustomerTariffQuote

def _policy_digest(snapshot: TariffSnapshot) -> str:
    payload = {
        "tariff_id": snapshot.tariff_id,
        "version": snapshot.version,
        "effective_from": snapshot.effective_from,
        "rates": [
            {"unit": r.unit.value, "provider_usd_per_unit": str(r.provider_usd_per_unit),
             "customer_credits_per_unit": r.customer_credits_per_unit}
            for r in sorted(snapshot.rates, key=lambda x: x.unit.value)
        ],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

def bind_tariff_quote_to_customer_credits(*, owner_id: str, quote_id: str,
        request_fingerprint: str, usage: UsageMeasurement, snapshot: TariffSnapshot,
        expires_at: datetime) -> BoundTariffQuote:
    if not isinstance(owner_id, str) or not owner_id.strip():
        raise TariffWalletBridgeError("owner_id is required")
    if expires_at.tzinfo is None:
        raise TariffWalletBridgeError("quote expiry must be timezone-aware")
    tq = quote_customer_tariff(quote_id=quote_id, request_fingerprint=request_fingerprint,
                               usage=usage, snapshot=snapshot)
    cq = CustomerCreditQuote(
        quote_id=tq.quote_id, owner_id=owner_id,
        request_fingerprint=tq.request_fingerprint,
        price_snapshot=CustomerPriceSnapshot(
            snapshot_id=snapshot.tariff_id, version=snapshot.version,
            currency="CREDIT", policy_digest=_policy_digest(snapshot)),
        credits_to_hold=tq.customer_credits * MICROCREDITS_PER_CREDIT,
        expires_at=expires_at)
    return BoundTariffQuote(tq.provider_cost_micro_usd, cq, tq)

def reserve_bound_tariff_quote(*, owner_id: str, idempotency_key: str,
        request_fingerprint: str, bound_quote: BoundTariffQuote,
        balance: CustomerCreditBalance, now: datetime,
        existing: CustomerCreditHold | None = None):
    return reserve_customer_credits(
        owner_id=owner_id, idempotency_key=idempotency_key,
        request_fingerprint_value=request_fingerprint, quote=bound_quote.customer_quote,
        balance=balance, now=now, existing=existing)

def capture_bound_tariff_hold(hold: CustomerCreditHold, balance: CustomerCreditBalance,
                              actual_credits: int):
    return capture_customer_credits(hold, balance, actual_credits)

def release_bound_tariff_hold(hold: CustomerCreditHold, balance: CustomerCreditBalance):
    return release_customer_credits(hold, balance)
