"""Service-role RPC adapter for the proposed generation outbox worker schema.

The job payload loader is injected deliberately: plaintext prompts are never
selected from the outbox table, and encrypted payload storage/fetch remains a
separate, explicitly configured boundary.
"""
from __future__ import annotations

from typing import Callable, Sequence
from uuid import uuid4

import httpx

from app.core.config import Settings
from app.services.generation_outbox_worker import (
    ClaimedGenerationEvent, GenerationJobEnvelope,
)
from app.services.outbox_worker_contract import OutboxLease
from app.services.provider_adapter import ProviderJobStatus
from app.services.supabase_rest import service_role_headers


class GenerationOutboxPersistenceError(RuntimeError):
    """A durable generation worker RPC failed or returned an invalid outcome."""


class SupabaseGenerationOutboxRepository:
    def __init__(
        self,
        settings: Settings,
        *,
        job_loader: Callable[[str], GenerationJobEnvelope],
        timeout_seconds: float = 5.0,
        rpc_call: Callable[[str, dict], object] | None = None,
    ) -> None:
        if not callable(job_loader):
            raise ValueError("a trusted encrypted job payload loader is required")
        self._settings = settings
        self._job_loader = job_loader
        self._timeout_seconds = timeout_seconds
        self._rpc_call = rpc_call

    def _rpc(self, function_name: str, payload: dict):
        if self._rpc_call is not None:
            try:
                return self._rpc_call(function_name, payload)
            except Exception as exc:
                raise GenerationOutboxPersistenceError(
                    f"generation RPC failed: {function_name}"
                ) from exc
        if not self._settings.supabase_url or not self._settings.supabase_service_role_key:
            raise GenerationOutboxPersistenceError("generation persistence is not configured")
        url = self._settings.supabase_url.rstrip("/") + f"/rest/v1/rpc/{function_name}"
        headers = service_role_headers(self._settings.supabase_service_role_key, prefer=None)
        try:
            with httpx.Client(timeout=self._timeout_seconds) as client:
                response = client.post(url, json=payload, headers=headers)
                response.raise_for_status()
                return response.json()
        except (httpx.HTTPError, ValueError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", "unavailable")
            raise GenerationOutboxPersistenceError(
                f"generation RPC unavailable: {function_name}:{status}"
            ) from exc

    @staticmethod
    def _scalar(value: object) -> str:
        if isinstance(value, list):
            if len(value) != 1:
                raise GenerationOutboxPersistenceError("invalid generation RPC scalar response")
            value = value[0]
        if not isinstance(value, str) or not value:
            raise GenerationOutboxPersistenceError("invalid generation RPC scalar response")
        return value

    def claim(
        self, *, worker_id: str, limit: int, lease_seconds: int,
        allow_expired_reclaim: bool, event_type: str,
    ) -> Sequence[ClaimedGenerationEvent]:
        result = self._rpc("claim_generation_outbox", {
            "p_worker_id": worker_id,
            "p_limit": limit,
            "p_lease_seconds": lease_seconds,
            "p_allow_expired_reclaim": allow_expired_reclaim,
            "p_event_type": event_type,
        })
        if not isinstance(result, list):
            raise GenerationOutboxPersistenceError("invalid generation claim response")
        events: list[ClaimedGenerationEvent] = []
        for row in result:
            if not isinstance(row, dict):
                raise GenerationOutboxPersistenceError("invalid generation claim row")
            try:
                token = row["fencing_token"]
                attempt = row["attempt"]
                if (isinstance(token, bool) or not isinstance(token, int)
                        or isinstance(attempt, bool) or not isinstance(attempt, int)):
                    raise ValueError("claim counters must be integers")
                lease = OutboxLease(
                    event_key=row["event_key"],
                    worker_id=row["lease_owner"],
                    fencing_token=token,
                    attempt=attempt,
                )
                events.append(ClaimedGenerationEvent(
                    outbox_id=row["outbox_id"],
                    job_id=row["job_id"],
                    event_type=row["event_type"],
                    lease=lease,
                ))
            except (KeyError, TypeError, ValueError) as exc:
                raise GenerationOutboxPersistenceError("invalid generation claim fields") from exc
        return tuple(events)

    def load_job(self, job_id: str) -> GenerationJobEnvelope:
        try:
            job = self._job_loader(job_id)
        except Exception as exc:
            raise GenerationOutboxPersistenceError("encrypted generation job load failed") from exc
        if not isinstance(job, GenerationJobEnvelope) or job.job_id != job_id:
            raise GenerationOutboxPersistenceError("encrypted generation job loader returned invalid data")
        return job

    @staticmethod
    def _lease_args(event: ClaimedGenerationEvent) -> dict:
        return {
            "p_job_id": event.job_id,
            "p_outbox_id": event.outbox_id,
            "p_worker_id": event.lease.worker_id,
            "p_fencing_token": event.lease.fencing_token,
        }

    def mark_submitting(self, event: ClaimedGenerationEvent) -> None:
        outcome = self._scalar(self._rpc(
            "mark_generation_job_submitting", self._lease_args(event),
        ))
        if outcome not in {"submitting", "already_submitting"}:
            raise GenerationOutboxPersistenceError("generation lease is stale before provider submit")

    def record_submission(
        self, event: ClaimedGenerationEvent, provider_job_id: str,
        status: ProviderJobStatus,
    ) -> None:
        if not isinstance(status, ProviderJobStatus) or status is ProviderJobStatus.UNKNOWN:
            raise GenerationOutboxPersistenceError("provider submission status is not recordable")
        payload = self._lease_args(event)
        payload.update({
            "p_provider_job_id": provider_job_id,
            "p_provider_status": status.value,
        })
        outcome = self._scalar(self._rpc("record_generation_job_submission", payload))
        if outcome not in {"recorded", "already_recorded"}:
            raise GenerationOutboxPersistenceError("provider submission persistence conflict")

    def acknowledge(self, event: ClaimedGenerationEvent) -> None:
        outcome = self._scalar(self._rpc("ack_generation_outbox", {
            "p_outbox_id": event.outbox_id,
            "p_worker_id": event.lease.worker_id,
            "p_fencing_token": event.lease.fencing_token,
        }))
        if outcome not in {"delivered", "already_delivered"}:
            raise GenerationOutboxPersistenceError("outbox acknowledgement rejected")

    def retry(
        self, event: ClaimedGenerationEvent, *, failure_class: str,
        delay_seconds: int, max_attempts: int,
    ) -> None:
        payload = {
            "p_outbox_id": event.outbox_id,
            "p_worker_id": event.lease.worker_id,
            "p_fencing_token": event.lease.fencing_token,
            "p_failure_class": failure_class,
            "p_delay_seconds": delay_seconds,
            "p_max_attempts": max_attempts,
        }
        outcome = self._scalar(self._rpc("retry_generation_outbox", payload))
        if outcome not in {"retry_scheduled", "dead"}:
            raise GenerationOutboxPersistenceError("outbox retry rejected")

    def mark_unknown(
        self, event: ClaimedGenerationEvent, *, reason_code: str,
    ) -> None:
        # Reason code is intentionally not persisted in the current SQL schema.
        # Keep it out of logs; the durable reconciliation event is the source of truth.
        reconcile_id = str(uuid4())
        payload = {
            "p_outbox_id": event.outbox_id,
            "p_worker_id": event.lease.worker_id,
            "p_fencing_token": event.lease.fencing_token,
            "p_reconcile_outbox_id": reconcile_id,
            "p_reconcile_event_key": f"reconcile:{reconcile_id}",
        }
        outcome = self._scalar(self._rpc("mark_generation_outbox_unknown", payload))
        if outcome != "reconciliation_queued":
            raise GenerationOutboxPersistenceError("unknown provider outcome could not be queued")

    def fail_before_submit(self, event: ClaimedGenerationEvent, *, reason_code: str) -> None:
        # The SQL function uses a fixed preflight_failed reason; never trust caller text.
        outcome = self._scalar(self._rpc(
            "fail_generation_before_submit", self._lease_args(event),
        ))
        if outcome != "failed_no_charge":
            raise GenerationOutboxPersistenceError("pre-submit failure transition rejected")
