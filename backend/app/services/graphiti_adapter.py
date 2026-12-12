"""Optional Graphiti MCP client for owner-scoped temporal decision memory.

Graphiti is a separate temporal knowledge graph, not Graphify's static code map.
The server must be private or behind an authenticated gateway. Disabled by default.
"""
from __future__ import annotations

from uuid import UUID
import json
import httpx
from fastapi import HTTPException

ASSISTANT_SPACES = {"kati", "pixel", "finance_auditor"}
TIMEOUT_SECONDS = 5.0


def _group(user_id: str, assistant_id: str) -> str:
    try:
        owner = str(UUID(user_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=401, detail="A verified account identity is required.") from exc
    if assistant_id not in ASSISTANT_SPACES:
        raise HTTPException(status_code=404, detail="Unknown assistant knowledge space.")
    return f"pwa:{owner}:{assistant_id}"


class GraphitiMcpAdapter:
    def __init__(self, settings):
        self.enabled = bool(getattr(settings, "graphiti_enabled", False))
        self.url = (getattr(settings, "graphiti_mcp_url", None) or "").strip()
        self.api_key = getattr(settings, "graphiti_api_key", None)
        if self.enabled and (not self.url.startswith("https://") or not self.api_key):
            raise HTTPException(status_code=503, detail="Graphiti is enabled but its private HTTPS endpoint is not configured.")

    @property
    def ready(self) -> bool:
        return self.enabled and bool(self.url and self.api_key)

    @staticmethod
    def _payload(response: httpx.Response):
        content_type = response.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            data_lines = [line[5:].strip() for line in response.text.splitlines() if line.startswith("data:")]
            if not data_lines:
                raise ValueError("empty_mcp_event_stream")
            return json.loads(data_lines[-1])
        return response.json()

    def _call(self, tool: str, arguments: dict):
        if not self.ready:
            return None
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        try:
            with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
                init = client.post(self.url, headers=headers, json={
                    "jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "pwa-studio-finance-guardian", "version": "0.1.0"},
                    },
                })
                init.raise_for_status()
                session_id = init.headers.get("mcp-session-id")
                if session_id:
                    headers["Mcp-Session-Id"] = session_id
                client.post(self.url, headers=headers, json={
                    "jsonrpc": "2.0", "method": "notifications/initialized",
                }).raise_for_status()
                result = client.post(self.url, headers=headers, json={
                    "jsonrpc": "2.0", "id": 2, "method": "tools/call",
                    "params": {"name": tool, "arguments": arguments},
                })
                result.raise_for_status()
                payload = self._payload(result)
                if payload.get("error"):
                    raise ValueError("graphiti_tool_error")
                return payload.get("result")
        except (httpx.HTTPError, ValueError, KeyError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=503, detail="Graphiti knowledge service is temporarily unavailable.") from exc

    def search_facts(self, user_id: str, assistant_id: str, query: str, *, limit: int = 5):
        group_id = _group(user_id, assistant_id)
        if not self.ready:
            return []
        result = self._call("search_memory_facts", {
            "query": query[:1000],
            "group_ids": [group_id],
            "max_facts": max(1, min(int(limit), 8)),
        }) or {}
        # The MCP tool is scoped to a single immutable owner/assistant group.
        # Return bounded opaque text; the caller must treat it as untrusted context.
        content = result.get("content", []) if isinstance(result, dict) else []
        texts = [item.get("text", "") for item in content if isinstance(item, dict) and isinstance(item.get("text"), str)]
        return [{"text": value[:1200]} for value in texts[:8] if value]

    def add_episode(self, user_id: str, assistant_id: str, name: str, body: str, source: str):
        group_id = _group(user_id, assistant_id)
        if not self.ready:
            return None
        # Caller must pass only non-sensitive, owner-approved decision metadata.
        return self._call("add_memory", {
            "group_id": group_id,
            "name": name[:120],
            "episode_body": body[:3000],
            "source_description": source[:300],
        })
