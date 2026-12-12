"""Optional Mem0 OSS REST adapter with consent-generation namespaces."""
from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

import httpx
from fastapi import HTTPException

ASSISTANT_SPACES = {"kati", "pixel", "finance_auditor"}
TIMEOUT_SECONDS = 5.0
MAX_RESULTS = 8
MAX_LIST_RESULTS = 1000


def _namespace(user_id: str, assistant_id: str, consent_version: int = 0) -> tuple[str, str]:
    try:
        owner = str(UUID(user_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=401, detail="A verified account identity is required.") from exc
    if assistant_id not in ASSISTANT_SPACES:
        raise HTTPException(status_code=404, detail="Unknown assistant memory space.")
    if isinstance(consent_version, bool) or not isinstance(consent_version, int) or consent_version < 0:
        raise HTTPException(status_code=422, detail="Invalid memory consent generation.")
    # Every consent generation gets a physically isolated remote tenant namespace.
    return f"pwa:{owner}:{assistant_id}:v{consent_version}", assistant_id


class Mem0OssAdapter:
    """REST client for a private, authenticated Mem0 OSS server (not Mem0 Cloud)."""

    def __init__(self, settings):
        self.enabled = bool(getattr(settings, "mem0_enabled", False))
        self.base_url = (getattr(settings, "mem0_base_url", None) or "").rstrip("/")
        self.api_key = getattr(settings, "mem0_api_key", None)
        if self.enabled and (not self.base_url or not self.api_key):
            raise HTTPException(status_code=503, detail="Mem0 OSS is enabled but not fully configured.")

    @property
    def ready(self) -> bool:
        return self.enabled and bool(self.base_url and self.api_key)

    def _request(self, method: str, path: str, *, payload=None, params=None,
                 before_request: Callable[[], None] | None = None):
        if not self.ready:
            return None
        try:
            # This guard is called immediately before every network operation.
            if before_request is not None:
                before_request()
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
            # Never return remote bodies, credentials, or internal URLs to callers.
            raise HTTPException(status_code=503, detail="Mem0 memory service is temporarily unavailable.") from exc

    def add_note(self, user_id: str, assistant_id: str, note_id: str, content: str, category: str,
                 *, consent_version: int = 0,
                 before_request: Callable[[], None] | None = None) -> dict | None:
        namespace, agent = _namespace(user_id, assistant_id, consent_version)
        if not self.ready:
            return None
        return self._request("POST", "/memories", payload={
            "messages": [{"role": "user", "content": content}],
            "user_id": namespace,
            "agent_id": agent,
            "metadata": {
                "source": "pwa_studio_manual_note",
                "source_note_id": str(note_id),
                "category": category,
                "consent_version": consent_version,
            },
            "infer": False,
        }, before_request=before_request)

    def list_memories(self, user_id: str, assistant_id: str, *, consent_version: int = 0,
                      before_request: Callable[[], None] | None = None) -> list[dict]:
        namespace, agent = _namespace(user_id, assistant_id, consent_version)
        if not self.ready:
            return []
        result = self._request("GET", "/memories", params={
            "user_id": namespace, "agent_id": agent, "top_k": MAX_LIST_RESULTS,
        }, before_request=before_request)
        if isinstance(result, list):
            rows = result
        elif isinstance(result, dict):
            rows = result.get("results", result.get("memories", []))
        else:
            rows = []
        # The inspected OSS endpoint has a hard 1,000-row ceiling and no cursor.
        # A full page may be truncated, so never treat it as a complete namespace.
        if len(rows) >= MAX_LIST_RESULTS:
            raise HTTPException(
                status_code=503,
                detail="Mem0 namespace exceeds the safe reconciliation limit.",
            )
        # Search/list filters are optimizations only; enforce immutable tenant scope.
        return [
            row for row in rows
            if isinstance(row, dict)
            and row.get("user_id") == namespace
            and row.get("agent_id") == agent
        ]

    def upsert_note_idempotent(
        self, user_id: str, assistant_id: str, note_id: str, content: str, category: str,
        *, consent_version: int = 0, before_request: Callable[[], None] | None = None,
    ) -> dict | None:
        """Repair the add/map crash window by reconciling exact source_note_id."""
        _namespace(user_id, assistant_id, consent_version)
        if not self.ready:
            return None
        matches = [
            row for row in self.list_memories(
                user_id, assistant_id, consent_version=consent_version,
                before_request=before_request,
            )
            if isinstance(row.get("metadata"), dict)
            and row["metadata"].get("source_note_id") == str(note_id)
            and row["metadata"].get("consent_version") == consent_version
        ]
        metadata = {
            "source": "pwa_studio_manual_note",
            "source_note_id": str(note_id),
            "category": category,
            "consent_version": consent_version,
        }
        if matches:
            matches.sort(key=lambda row: str(row.get("id", "")))
            memory_id = matches[0].get("id")
            if not isinstance(memory_id, str):
                raise HTTPException(status_code=502, detail="Mem0 returned an invalid memory identifier.")
            updated = self.update_memory(
                user_id, assistant_id, memory_id, content, metadata,
                consent_version=consent_version, before_request=before_request,
            )
            for duplicate in matches[1:]:
                duplicate_id = duplicate.get("id")
                if isinstance(duplicate_id, str):
                    self.delete_memory(
                        user_id, assistant_id, duplicate_id,
                        consent_version=consent_version, before_request=before_request,
                    )
            return updated if isinstance(updated, dict) else {"id": memory_id}
        result = self.add_note(
            user_id, assistant_id, note_id, content, category,
            consent_version=consent_version, before_request=before_request,
        )
        if not isinstance(result, dict):
            return None
        rows = result.get("results")
        if isinstance(rows, list) and rows and isinstance(rows[0], dict):
            return rows[0]
        return result

    def search(self, user_id: str, assistant_id: str, query: str, *, limit: int = MAX_RESULTS,
               consent_version: int = 0,
               before_request: Callable[[], None] | None = None) -> list[dict]:
        namespace, agent = _namespace(user_id, assistant_id, consent_version)
        if not self.ready:
            return []
        result = self._request("POST", "/search", payload={
            "query": query[:2000],
            "filters": {"user_id": namespace, "agent_id": agent},
            "top_k": max(1, min(int(limit), MAX_RESULTS)),
        }, before_request=before_request) or {}
        rows = result.get("results", []) if isinstance(result, dict) else result if isinstance(result, list) else []
        return [
            row for row in rows
            if isinstance(row, dict)
            and row.get("user_id") == namespace
            and row.get("agent_id") == agent
        ]

    def _assert_memory_scope(self, namespace: str, agent: str, memory_uuid: str,
                             before_request: Callable[[], None] | None = None) -> None:
        if not self.ready:
            return
        row = self._request("GET", f"/memories/{memory_uuid}", before_request=before_request)
        if not isinstance(row, dict) or row.get("user_id") != namespace or row.get("agent_id") != agent:
            raise HTTPException(status_code=404, detail="Memory item not found.")

    def update_memory(self, user_id: str, assistant_id: str, memory_id: str, text: str,
                      metadata: dict | None = None, *, consent_version: int = 0,
                      before_request: Callable[[], None] | None = None) -> dict | None:
        namespace, agent = _namespace(user_id, assistant_id, consent_version)
        try:
            memory_uuid = str(UUID(memory_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=404, detail="Memory item not found.") from exc
        if not self.ready:
            return None
        self._assert_memory_scope(namespace, agent, memory_uuid, before_request)
        payload = {"text": text}
        if metadata is not None:
            payload["metadata"] = metadata
        return self._request("PUT", f"/memories/{memory_uuid}", payload=payload, before_request=before_request)

    def delete_memory(self, user_id: str, assistant_id: str, memory_id: str, *,
                      consent_version: int = 0,
                      before_request: Callable[[], None] | None = None) -> dict | None:
        namespace, agent = _namespace(user_id, assistant_id, consent_version)
        try:
            memory_uuid = str(UUID(memory_id))
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(status_code=404, detail="Memory item not found.") from exc
        if not self.ready:
            return None
        self._assert_memory_scope(namespace, agent, memory_uuid, before_request)
        return self._request("DELETE", f"/memories/{memory_uuid}", before_request=before_request)

    def delete_namespace(self, user_id: str, assistant_id: str, *, consent_version: int = 0,
                         before_request: Callable[[], None] | None = None) -> dict | None:
        namespace, agent = _namespace(user_id, assistant_id, consent_version)
        if not self.ready:
            return None
        return self._request(
            "DELETE", "/memories",
            params={"user_id": namespace, "agent_id": agent},
            before_request=before_request,
        )
