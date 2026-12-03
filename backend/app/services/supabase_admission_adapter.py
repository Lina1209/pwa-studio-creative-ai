"""Fail-closed durable idempotency reservation adapter for Supabase RPC."""
from __future__ import annotations
import logging
import httpx
from app.core.config import Settings
from app.services.ai_admission_contract import AdmissionDecision, AdmissionRequest, AdmissionStatus, AdmissionUnavailable, AdmissionRejected
from app.services.supabase_rest import service_role_headers

logger = logging.getLogger(__name__)

class SupabaseAdmissionReservationAdapter:
    """Atomically reserve request identity; no prompt, quota, settlement or replay storage."""
    def __init__(self, settings: Settings, *, timeout_seconds: float = 5.0):
        self._settings = settings
        self._timeout_seconds = timeout_seconds

    def reserve(self, request: AdmissionRequest) -> AdmissionDecision:
        if not isinstance(request, AdmissionRequest):
            raise AdmissionUnavailable("invalid_admission_request")
        if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
            raise AdmissionUnavailable("supabase_admission_not_configured")
        url = self._settings.supabase_url.rstrip("/") + "/rest/v1/rpc/reserve_ai_admission"
        payload = {
            "p_user_id": request.user_id,
            "p_idempotency_key": request.idempotency_key,
            "p_request_fingerprint": request.reservation_fingerprint,
            "p_operation": request.operation,
            "p_units": request.units,
        }
        headers = service_role_headers(self._settings.supabase_service_role_key, prefer=None)
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                result = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", "unavailable")
            logger.warning("AI admission RPC unavailable: error_type=%s status_code=%s", type(exc).__name__, status_code)
            raise AdmissionUnavailable("admission_persistence_unavailable") from exc
        if isinstance(result, list):
            if len(result) != 1:
                raise AdmissionUnavailable("invalid_admission_rpc_response")
            result = result[0]
        if not isinstance(result, dict):
            raise AdmissionUnavailable("invalid_admission_rpc_response")
        outcome = result.get("outcome")
        reservation_id = result.get("reservation_id")
        if outcome == "created" and isinstance(reservation_id, str) and reservation_id:
            return AdmissionDecision(status=AdmissionStatus.ADMITTED, reservation_id=reservation_id)
        if outcome == "duplicate":
            raise AdmissionUnavailable("duplicate_request_in_progress_or_result_not_cached")
        if outcome == "conflict":
            raise AdmissionRejected("idempotency_key_payload_conflict")
        raise AdmissionUnavailable("invalid_admission_rpc_outcome")
