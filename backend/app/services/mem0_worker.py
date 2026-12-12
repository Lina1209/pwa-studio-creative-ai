"""Consent-fenced Mem0 outbox worker. It never reads note content or calls Mem0 OSS."""
from __future__ import annotations
from uuid import UUID
import httpx
from fastapi import HTTPException
from app.core.config import Settings
from app.services.mem0_gateway_client import ASSISTANT_SPACES, Mem0GatewayClient
from app.services.supabase_rest import service_role_headers

class Mem0WorkerError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code); self.code = code[:64]

class Mem0OutboxWorker:
    def __init__(self, settings: Settings, gateway: Mem0GatewayClient | None = None):
        self.settings = settings
        self.gateway = gateway or Mem0GatewayClient(settings)
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise Mem0WorkerError("supabase_not_configured")
    def _request(self, method: str, path: str, *, params=None, payload=None):
        try:
            response = httpx.request(method, f"{self.settings.supabase_url.rstrip('/')}/rest/v1/{path}",
                headers=service_role_headers(self.settings.supabase_service_role_key, prefer="return=representation"),
                params=params, json=payload, timeout=10.0)
            response.raise_for_status()
            return response.json() if response.content else []
        except httpx.HTTPError as exc: raise Mem0WorkerError("supabase_request_failed") from exc
    def _rpc(self, name: str, payload: dict): return self._request("POST", f"rpc/{name}", payload=payload)
    @staticmethod
    def _uuid(value: object) -> str:
        try: return str(UUID(str(value)))
        except (ValueError, TypeError, AttributeError) as exc: raise Mem0WorkerError("invalid_event_identifier") from exc
    @staticmethod
    def _version(payload: dict, key: str = "consent_version") -> int:
        value = payload.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0: raise Mem0WorkerError("invalid_event_generation")
        return value
    def _process_event(self, event: dict, event_id: int, claim_token: str) -> str:
        owner_id = self._uuid(event.get("user_id")); assistant_id = event.get("assistant_id")
        if assistant_id not in ASSISTANT_SPACES: raise Mem0WorkerError("invalid_assistant_space")
        event_type = event.get("event_type"); payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}
        common = {"event_id": event_id, "claim_token": claim_token, "owner_id": owner_id, "assistant_id": assistant_id}
        if event_type == "upsert_note":
            self.gateway.execute("upsert", {**common, "note_id": self._uuid(event.get("source_note_id")), "consent_generation": self._version(payload)})
            return "note_upserted"
        if event_type == "sync_namespace":
            self.gateway.execute("reconcile", {**common, "consent_generation": self._version(payload), "cursor": None})
            return "namespace_reconciled"
        if event_type == "delete_note":
            self.gateway.execute("delete_note", {**common, "note_id": self._uuid(event.get("source_note_id")), "consent_generation": self._version(payload)})
            return "note_deleted"
        if event_type == "delete_namespace":
            event_gen = self._version(payload, "consent_version"); target = self._version(payload, "target_consent_version")
            if target + 1 != event_gen: raise Mem0WorkerError("invalid_namespace_delete_generation")
            self.gateway.execute("delete_generation", {**common, "target_generation": target, "event_generation": event_gen})
            return "old_generation_deleted"
        raise Mem0WorkerError("unknown_event_type")
    def _settle_complete(self, event_id: int, claim_token: str) -> bool:
        return self._rpc("mem0_complete_sync_event", {"p_event_id": event_id, "p_claim_token": claim_token}) is True
    def _settle_fail(self, event_id: int, claim_token: str, code: str):
        self._rpc("mem0_fail_sync_event", {"p_event_id": event_id, "p_claim_token": claim_token, "p_error_code": code[:64]})
    def process_batch(self, *, limit: int = 1, lease_seconds: int = 600) -> dict:
        if not self.gateway.ready: return {"claimed": 0, "completed": 0, "retried": 0, "disabled": True}
        if not 1 <= limit <= 50 or not 10 <= lease_seconds <= 600: raise ValueError("Worker claim bounds are outside the supported range.")
        claimed = self._rpc("mem0_claim_sync_events", {"p_limit": limit, "p_lease_seconds": lease_seconds})
        if not isinstance(claimed, list): raise Mem0WorkerError("claim_response_invalid")
        completed = retried = stale_claims = 0; outcomes: dict[str, int] = {}
        for event in claimed:
            if not isinstance(event, dict): retried += 1; continue
            try:
                event_id = int(event["id"]); token = self._uuid(event["claim_token"])
                outcome = self._process_event(event, event_id, token)
                if self._settle_complete(event_id, token):
                    completed += 1; outcomes[outcome] = outcomes.get(outcome, 0) + 1
                else: stale_claims += 1
            except Exception as exc:
                try:
                    event_id = int(event["id"]); token = self._uuid(event["claim_token"])
                    code = exc.code if isinstance(exc, Mem0WorkerError) else ("mem0_gateway_unavailable" if isinstance(exc, HTTPException) else "worker_error")
                    self._settle_fail(event_id, token, code); retried += 1
                except Exception: retried += 1
        return {"claimed": len(claimed), "completed": completed, "retried": retried, "stale_claims": stale_claims, "outcomes": outcomes}
