"""Optional Mem0 OSS REST adapter.

This adapter is deliberately dormant unless MEM0_ENABLED=true and both a private
base URL and API key are configured. Supabase remains the consent/ownership source
of truth; callers must authorize the user and assistant space before every call.
"""
from __future__ import annotations

from uuid import UUID

import httpx
from fastapi import HTTPException

ASSISTANT_SPACES = {"kati", "pixel", "finance_auditor"}
TIMEOUT_SECONDS = 5.0
MAX_RESULTS = 8


def _namespace(user_id: str, assistant_id: str) -> tuple[str, str]:
    try:
        owner = str(UUID(user_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=401, detail="A verified account identity is required.") from exc
    if assistant_id not in ASSISTANT_SPACES:
        raise HTTPException(status_code=404, detail="Unknown assistant memory space.")
    # The unique user_id is the hard tenant boundary, not a client-provided filter.
    return f"pwa:{owner}:{assistant_id}", assistant_id


class Mem0OssAdapter:
    """Small REST client for a private Mem0 OSS server (not Mem0 Cloud)."""

    def __init__(self, settings):
        self.enabled = bool(getattr(settings, "mem0_enabled", False))
        self.base_url = (getattr(settings, "mem0_base_url", None) or "").rstrip("/")
        self.api_key = getattr(settings, "mem0_api_key", None)
        if self.enabled and (not self.base_url or not self.api_key):
            raise HTTPException(status_code=503, detail="Mem0 OSS is enabled but not fully configured.")

    @property
    def ready(self) -> bool:
        return self.enabled and bool(self.base_url and self.api_key)

    def _request(self, method: str, path: str, *, payload=None, params=None):
        if not self.ready:
            return None
        try:
            response = httpx.request(
                method,
                f"{self.base_url}{path}",
                headers={"X-API-Key": self.api_key, "Content-Type": "application/json"},
                json=payload,
                params=params,
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            return response.json() if response.content else {}
        except httpx.HTTPError as exc:
            # Do not expose remote response bodies, keys, or internal URLs to clients.
            raise HTTPException(status_code=503, detail="Mem0 memory service is temporarily unavailable.") from exc

    def add_note(self, user_id: str, assistant_id: str, note_id: str, content: str, category: str) -> dict | None:
        namespace, agent = _namespace(user_id, assistant_id)
        if not self.ready:
            return None
        return self._request("POST", "/memories", payload={
            "messages": [{"role": "user", "content": content}],
            "user_id": namespace,
            "agent_id": agent,
            "metadata": {"source": "pwa_studio_manual_note", "source_note_id": str(note_id), "category": category},
            "infer": False,
        })

    def search(self, user_id: str, assistant_id: str, query: str, *, limit: int = MAX_RESULTS) -> list[dict]:
        namespace, agent = _namespace(user_id, assistant_id)
        if not self.ready:
            return []
        result = self._request("POST", "/search", payload={
            "query": query[:2000],
            "filters": {"user_id": namespace, "agent_id": agent},
            "top_k": max(1, min(int(limit), MAX_RESULTS)),
        }) or {}
        rows = result.get("results", []) if isinstance(result, dict) else result if isinstance(result, list) else []
        # Search filters are a query optimization, not an authorization boundary.
        # Validate the immutable owner + assistant fields on every returned row.
        return [
            row for row in rows
            if isinstance(row, dict)
            and row.get("user_id") == namespace
            and row.get("agent_id") == agent
        ]

    def _assert_memory_scope(self, namespace: str, agent: str, memory_uuid: str) -> None:
        if not self.ready:
            return
        row = self._request("GET", f"/memories/{memory_uuid}")
        if not isinstance(row, dict) or row.get("user_id") != namespace or row.get("agent_id") != agent:
            raise HTTPException(status_code=404, detail="Memory item not found.")

    def update_memory(self, user_id: str, assistant_id: str, memory_id: str, text: str, metadata: dict | None = None) -> dict | None:
        namespace, agent = _namespace(user_id, assistant_id)
        try:
            memory_uuid = str(UUID(memory_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=404, detail="Memory item not found.") from exc
        if not self.ready:
            return None
        self._assert_memory_scope(namespace, agent, memory_uuid)
        payload = {"text": text}
        if metadata is not None:
            payload["metadata"] = metadata
        return self._request("PUT", f"/memories/{memory_uuid}", payload=payload)

    def delete_memory(self, user_id: str, assistant_id: str, memory_id: str) -> dict | None:
        namespace, agent = _namespace(user_id, assistant_id)
        try:
            memory_uuid = str(UUID(memory_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=404, detail="Memory item not found.") from exc
        if not self.ready:
            return None
        self._assert_memory_scope(namespace, agent, memory_uuid)
        return self._request("DELETE", f"/memories/{memory_uuid}")

    def delete_namespace(self, user_id: str, assistant_id: str) -> dict | None:
        namespace, agent = _namespace(user_id, assistant_id)
        if not self.ready:
            return None
        # The OSS API supports deleting by user_id; this user_id is unique per assistant.
        return self._request("DELETE", "/memories", params={"user_id": namespace, "agent_id": agent})
