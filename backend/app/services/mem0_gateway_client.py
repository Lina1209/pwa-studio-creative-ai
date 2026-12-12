"""Narrow mTLS client for the private Mem0 authorization gateway.

This process never receives note text or Mem0 identifiers and has no Mem0 admin key.
"""
from __future__ import annotations
from uuid import UUID
import httpx
from fastapi import HTTPException

ASSISTANT_SPACES = {"kati", "pixel", "finance_auditor"}
TIMEOUT_SECONDS = 8.0
_ALLOWED = {
    "upsert": "/internal/v1/memory-notes:upsert",
    "reconcile": "/internal/v1/memory-namespaces:reconcile",
    "delete_note": "/internal/v1/memory-notes:delete",
    "delete_generation": "/internal/v1/memory-namespaces:delete-generation",
    "search": "/internal/v1/memory-search",
}
_REQUIRED = {
    "upsert": {"event_id", "claim_token", "owner_id", "assistant_id", "note_id", "consent_generation"},
    "reconcile": {"event_id", "claim_token", "owner_id", "assistant_id", "consent_generation", "cursor"},
    "delete_note": {"event_id", "claim_token", "owner_id", "assistant_id", "note_id", "consent_generation"},
    "delete_generation": {"event_id", "claim_token", "owner_id", "assistant_id", "target_generation", "event_generation"},
}
_FORBIDDEN = {"content", "text", "messages", "memory_id", "mem0_memory_id", "upstream_url", "path", "headers"}

def _uuid(value: object, field: str) -> str:
    try: return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError) as exc: raise ValueError(f"invalid_{field}") from exc

class Mem0GatewayClient:
    """Fixed-operation client. mTLS is mandatory whenever Mem0 is enabled."""
    def __init__(self, settings):
        self.enabled = bool(getattr(settings, "mem0_enabled", False))
        self.base_url = (getattr(settings, "mem0_gateway_url", None) or "").rstrip("/")
        self.cert = getattr(settings, "mem0_gateway_client_cert", None)
        self.key = getattr(settings, "mem0_gateway_client_key", None)
        self.ca = getattr(settings, "mem0_gateway_ca_bundle", None)
        self._ready = bool(self.enabled and self.base_url and self.cert and self.key and self.ca)
        if self.enabled and not self._ready:
            raise HTTPException(status_code=503, detail="Private memory gateway mTLS is not fully configured.")
        if self._ready and not self.base_url.startswith("https://"):
            raise HTTPException(status_code=503, detail="Private memory gateway requires HTTPS.")
    @property
    def ready(self) -> bool: return self._ready
    def _validate(self, operation: str, payload: dict) -> dict:
        if operation not in _REQUIRED or not isinstance(payload, dict): raise ValueError("unsupported_gateway_operation")
        if set(payload) & _FORBIDDEN or set(payload) != _REQUIRED[operation]: raise ValueError("invalid_gateway_payload_shape")
        clean = dict(payload)
        clean["owner_id"] = _uuid(clean["owner_id"], "owner")
        clean["claim_token"] = _uuid(clean["claim_token"], "claim_token")
        if clean["assistant_id"] not in ASSISTANT_SPACES: raise ValueError("invalid_assistant_space")
        if isinstance(clean["event_id"], bool) or not isinstance(clean["event_id"], int) or clean["event_id"] <= 0: raise ValueError("invalid_event_id")
        key = "consent_generation" if operation != "delete_generation" else "event_generation"
        gen = clean[key]
        if isinstance(gen, bool) or not isinstance(gen, int) or gen < 0: raise ValueError("invalid_consent_generation")
        if operation == "delete_generation":
            target = clean["target_generation"]
            if isinstance(target, bool) or not isinstance(target, int) or target < 0 or target + 1 != gen: raise ValueError("invalid_delete_generation")
        if operation in {"upsert", "delete_note"}: clean["note_id"] = _uuid(clean["note_id"], "note")
        if operation == "reconcile" and clean["cursor"] is not None: clean["cursor"] = _uuid(clean["cursor"], "cursor")
        return clean
    def execute(self, operation: str, payload: dict) -> dict:
        if not self.ready: raise HTTPException(status_code=503, detail="Private memory gateway is disabled or unavailable.")
        clean = self._validate(operation, payload)
        try:
            response = httpx.post(f"{self.base_url}{_ALLOWED[operation]}", json=clean,
                cert=(self.cert, self.key), verify=self.ca, timeout=TIMEOUT_SECONDS,
                follow_redirects=False, headers={"Content-Type": "application/json"})
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict) or data.get("accepted") is not True:
                raise HTTPException(status_code=503, detail="Private memory gateway rejected the operation.")
            return data
        except HTTPException: raise
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(status_code=503, detail="Private memory gateway is temporarily unavailable.") from exc
