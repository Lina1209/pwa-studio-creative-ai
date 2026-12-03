"""Service-role RPC adapter for provider-status reconciliation events."""
from __future__ import annotations

from typing import Callable, Sequence

import httpx

from app.core.config import Settings
from app.services.generation_outbox_worker import ClaimedGenerationEvent
from app.services.generation_reconciliation_worker import ReconciliationJob
from app.services.outbox_worker_contract import OutboxLease
from app.services.supabase_rest import service_role_headers


class GenerationReconciliationPersistenceError(RuntimeError):
    """A reconciliation RPC failed or returned an invalid result."""


class SupabaseGenerationReconciliationRepository:
    def __init__(
        self,
        settings: Settings,
        *,
        job_loader: Callable[[str], ReconciliationJob],
        timeout_seconds: float = 5.0,
        rpc_call: Callable[[str, dict], object] | None = None,
    ) -> None:
        if not callable(job_loader):
            raise ValueError("trusted reconciliation job loader is required")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, (int, float)) or not 0.1 <= timeout_seconds <= 30:
            raise ValueError("timeout_seconds must be between 0.1 and 30")
        self._settings = settings
        self._job_loader = job_loader
        self._timeout = float(timeout_seconds)
        self._rpc_call = rpc_call

    def _rpc(self, name: str, payload: dict):
        if self._rpc_call is not None:
            try:
                return self._rpc_call(name, payload)
            except Exception as exc:
                raise GenerationReconciliationPersistenceError(
                    f"reconciliation RPC failed: {name}"
                ) from exc
        if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
            raise GenerationReconciliationPersistenceError("reconciliation persistence is not configured")
        url = self._settings.supabase_url.rstrip("/") + f"/rest/v1/rpc/{name}"
        headers = service_role_headers(self._settings.supabase_service_role_key, prefer=None)
        try:
            with httpx.Client(timeout=self._timeout) as client:
                response = client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", "unavailable")
            raise GenerationReconciliationPersistenceError(
                f"reconciliation RPC unavailable: {name}:{status}"
            ) from exc

    @staticmethod
    def _scalar(value: object) -> str:
        if isinstance(value, list):
            if len(value) != 1:
                raise GenerationReconciliationPersistenceError("invalid reconciliation RPC scalar")
            value = value[0]
        if not isinstance(value, str) or not value:
            raise GenerationReconciliationPersistenceError("invalid reconciliation RPC scalar")
        return value

    def claim(
        self, *, worker_id: str, limit: int, lease_seconds: int,
        allow_expired_reclaim: bool, event_type: str,
    ) -> Sequence[ClaimedGenerationEvent]:
        if event_type != "generation.reconcile":
            raise GenerationReconciliationPersistenceError("reconciliation worker event filter rejected")
        result = self._rpc("claim_generation_outbox", {
            "p_worker_id": worker_id, "p_limit": limit,
            "p_lease_seconds": lease_seconds,
            "p_allow_expired_reclaim": allow_expired_reclaim,
            "p_event_type": "generation.reconcile",
        })
        if not isinstance(result, list):
            raise GenerationReconciliationPersistenceError("invalid reconciliation claim response")
        events = []
        for row in result:
            if not isinstance(row, dict):
                raise GenerationReconciliationPersistenceError("invalid reconciliation claim row")
            try:
                token, attempt = row["fencing_token"], row["attempt"]
                if isinstance(token, bool) or not isinstance(token, int) or isinstance(attempt, bool) or not isinstance(attempt, int):
                    raise ValueError("invalid lease counters")
                lease = OutboxLease(row["event_key"], row["lease_owner"], token, attempt)
                event = ClaimedGenerationEvent(
                    row["outbox_id"], row["job_id"], row["event_type"], lease,
                )
                if event.event_type != "generation.reconcile":
                    raise ValueError("wrong event type")
                events.append(event)
            except (KeyError, TypeError, ValueError) as exc:
                raise GenerationReconciliationPersistenceError("invalid reconciliation claim fields") from exc
        return tuple(events)

    def load_reconciliation_job(self, job_id: str) -> ReconciliationJob:
        try:
            job = self._job_loader(job_id)
        except Exception as exc:
            raise GenerationReconciliationPersistenceError("reconciliation job load failed") from exc
        if not isinstance(job, ReconciliationJob) or job.job_id != job_id:
            raise GenerationReconciliationPersistenceError("reconciliation loader returned invalid job")
        return job

    @staticmethod
    def _lease_payload(event: ClaimedGenerationEvent) -> dict:
        return {
            "p_outbox_id": event.outbox_id,
            "p_job_id": event.job_id,
            "p_worker_id": event.lease.worker_id,
            "p_fencing_token": event.lease.fencing_token,
        }

    def record_provider_observation(self, event, status) -> None:
        from app.services.provider_adapter import ProviderStatus
        if not isinstance(status, ProviderStatus):
            raise GenerationReconciliationPersistenceError("provider status observation is invalid")
        payload = self._lease_payload(event)
        payload.update({
            "p_provider_job_id": self.load_reconciliation_job(event.job_id).provider_job_id,
            "p_provider_status": status.status.value,
        })
        result = self._scalar(self._rpc("record_generation_reconciliation_observation", payload))
        if result != "recorded":
            raise GenerationReconciliationPersistenceError("provider observation rejected by persistence")

    def acknowledge(self, event: ClaimedGenerationEvent) -> None:
        result = self._scalar(self._rpc("ack_generation_outbox", {
            "p_outbox_id": event.outbox_id,
            "p_worker_id": event.lease.worker_id,
            "p_fencing_token": event.lease.fencing_token,
        }))
        if result not in {"delivered", "already_delivered"}:
            raise GenerationReconciliationPersistenceError("reconciliation acknowledgement rejected")

    def retry_reconciliation(self, event, *, delay_seconds: int, reason_code: str) -> None:
        if reason_code not in {"provider_job_still_running", "provider_status_unknown"}:
            raise GenerationReconciliationPersistenceError("unsupported reconciliation reason")
        result = self._scalar(self._rpc("retry_generation_reconciliation", {
            **self._lease_payload(event),
            "p_delay_seconds": delay_seconds,
            "p_reason_code": reason_code,
        }))
        if result != "retry_scheduled":
            raise GenerationReconciliationPersistenceError("reconciliation retry rejected")
