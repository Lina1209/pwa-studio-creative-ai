"""Fail-closed Supabase reservation and settlement RPC adapter.

Only opaque request digests and measured usage/cost metadata are persisted.
Prompt text, assistant replies, credentials, and provider response bodies are excluded.
"""
from __future__ import annotations

import logging
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import httpx

from app.core.config import Settings
from app.services.ai_admission_contract import (
    AdmissionDecision, AdmissionRequest, AdmissionStatus,
    AdmissionUnavailable, AdmissionRejected,
)
from app.services.ai_service import AIResult
from app.services.supabase_rest import service_role_headers

logger = logging.getLogger(__name__)
_MICRO_USD = Decimal("1000000")


def _micro_usd(value: Decimal | None) -> int | None:
    if value is None:
        return None
    try:
        amount = Decimal(value)
        if not amount.is_finite() or amount < 0:
            return None
        return int((amount * _MICRO_USD).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError, ValueError):
        return None


class SupabaseAdmissionReservationAdapter:
    """Atomic reservation and idempotent settlement via service-only database RPCs."""

    def __init__(self, settings: Settings, *, timeout_seconds: float = 5.0):
        self._settings = settings
        self._timeout_seconds = timeout_seconds

    def _rpc(self, function_name: str, payload: dict):
        if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
            raise AdmissionUnavailable("supabase_admission_not_configured")
        url = self._settings.supabase_url.rstrip("/") + f"/rest/v1/rpc/{function_name}"
        headers = service_role_headers(self._settings.supabase_service_role_key, prefer=None)
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", "unavailable")
            logger.warning("AI admission RPC unavailable: function=%s error_type=%s status_code=%s",
                           function_name, type(exc).__name__, status_code)
            raise AdmissionUnavailable("admission_persistence_unavailable") from exc

    @staticmethod
    def _one_row(result):
        if isinstance(result, list):
            if len(result) != 1:
                raise AdmissionUnavailable("invalid_admission_rpc_response")
            result = result[0]
        if not isinstance(result, dict):
            raise AdmissionUnavailable("invalid_admission_rpc_response")
        return result

    def reserve(self, request: AdmissionRequest) -> AdmissionDecision:
        if not isinstance(request, AdmissionRequest):
            raise AdmissionUnavailable("invalid_admission_request")
        result = self._one_row(self._rpc("reserve_ai_admission", {
            "p_user_id": request.user_id,
            "p_idempotency_key": request.idempotency_key,
            "p_request_fingerprint": request.reservation_fingerprint,
            "p_operation": request.operation,
            "p_units": request.units,
        }))
        outcome = result.get("outcome")
        reservation_id = result.get("reservation_id")
        if outcome == "created" and isinstance(reservation_id, str) and reservation_id:
            return AdmissionDecision(status=AdmissionStatus.ADMITTED, reservation_id=reservation_id)
        if outcome == "duplicate":
            raise AdmissionUnavailable("duplicate_request_in_progress_or_result_not_cached")
        if outcome == "conflict":
            raise AdmissionRejected("idempotency_key_payload_conflict")
        raise AdmissionUnavailable("invalid_admission_rpc_outcome")

    def settle(self, reservation_id: str, provider: str, result: AIResult) -> None:
        if not reservation_id:
            raise AdmissionUnavailable("reservation_id_required")
        response = self._rpc("settle_ai_admission", {
            "p_reservation_id": reservation_id,
            "p_provider": provider[:64],
            "p_model": result.actual_model[:160],
            "p_input_tokens": result.input_tokens,
            "p_cached_input_tokens": result.cached_input_tokens,
            "p_output_tokens": result.output_tokens,
            "p_provider_cost_micro_usd": _micro_usd(result.cost_usd),
            "p_cost_source": (result.cost_source or "")[:64] or None,
        })
        if response not in ("settled", "already_settled"):
            raise AdmissionUnavailable("ai_reservation_settlement_conflict")

    def reserve_credit_hold(self, reservation_id: str, user_id: str,
                            held_microcredits: int, price_snapshot_id: str) -> None:
        if (not reservation_id or not user_id or not price_snapshot_id
                or isinstance(held_microcredits, bool)
                or not isinstance(held_microcredits, int) or held_microcredits < 1):
            raise AdmissionUnavailable("invalid_studio_credit_hold")
        outcome = self._rpc("reserve_studio_credit_hold", {
            "p_reservation_id": reservation_id,
            "p_user_id": user_id,
            "p_held_microcredits": held_microcredits,
            "p_price_snapshot_id": price_snapshot_id,
        })
        if outcome in ("held", "already_held"):
            return
        if outcome == "insufficient_funds":
            raise AdmissionRejected("insufficient_studio_credits")
        raise AdmissionUnavailable("studio_credit_hold_unavailable")

    def settle_with_credits(self, reservation_id: str, provider: str,
                            result: AIResult, actual_charge_microcredits: int) -> None:
        if (not reservation_id or isinstance(actual_charge_microcredits, bool)
                or not isinstance(actual_charge_microcredits, int)
                or actual_charge_microcredits < 0):
            raise AdmissionUnavailable("invalid_studio_credit_settlement")
        outcome = self._rpc("settle_ai_admission_with_credits", {
            "p_reservation_id": reservation_id,
            "p_provider": provider[:64],
            "p_model": result.actual_model[:160],
            "p_input_tokens": result.input_tokens,
            "p_cached_input_tokens": result.cached_input_tokens,
            "p_output_tokens": result.output_tokens,
            "p_provider_cost_micro_usd": _micro_usd(result.cost_usd),
            "p_cost_source": (result.cost_source or "")[:64] or None,
            "p_actual_charge_microcredits": actual_charge_microcredits,
        })
        if outcome not in ("settled", "already_settled"):
            raise AdmissionUnavailable("studio_credit_settlement_conflict")

    def mark_outcome_with_credits(self, reservation_id: str, status: str,
                                  failure_code: str) -> None:
        if status not in {"failed_no_charge", "unknown_outcome"}:
            raise ValueError("unsupported reservation outcome")
        outcome = self._rpc("mark_ai_admission_outcome_with_credits", {
            "p_reservation_id": reservation_id,
            "p_status": status,
            "p_failure_code": failure_code[:64],
        })
        if outcome not in ("marked", "already_marked"):
            raise AdmissionUnavailable("studio_credit_outcome_conflict")

    def mark_outcome(self, reservation_id: str, status: str, failure_code: str) -> None:
        if status not in {"failed_no_charge", "unknown_outcome"}:
            raise ValueError("unsupported reservation outcome")
        response = self._rpc("mark_ai_admission_outcome", {
            "p_reservation_id": reservation_id,
            "p_status": status,
            "p_failure_code": failure_code[:64],
        })
        if response not in ("marked", "already_marked", "already_settled"):
            raise AdmissionUnavailable("ai_reservation_outcome_conflict")
