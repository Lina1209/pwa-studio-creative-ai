"""Read-only adapter for a versioned Graphify JSON artifact.

Graphify's CI code graph is not a runtime MCP server. This adapter exposes a
small, bounded query surface only when a trusted artifact path is configured.
"""
from __future__ import annotations

import json
from pathlib import Path


MAX_INDEX_BYTES = 1_000_000
MAX_RESULTS = 8


def search_graphify_index(path: str | None, query: str, *, limit: int = MAX_RESULTS) -> dict:
    if not path:
        return {"status": "not_configured", "nodes": [], "edges": []}
    index_path = Path(path)
    try:
        if not index_path.is_file() or index_path.stat().st_size > MAX_INDEX_BYTES:
            return {"status": "unavailable", "nodes": [], "edges": []}
        payload = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {"status": "unavailable", "nodes": [], "edges": []}
    if not isinstance(payload, dict) or not isinstance(payload.get("nodes"), list):
        return {"status": "invalid_index", "nodes": [], "edges": []}
    terms = {part.lower() for part in query.split() if len(part) > 2}
    matches = []
    for node in payload["nodes"]:
        if not isinstance(node, dict):
            continue
        haystack = " ".join(str(node.get(key, "")) for key in ("name", "path", "summary")).lower()
        if not terms or any(term in haystack for term in terms):
            matches.append({
                "name": str(node.get("name", ""))[:120],
                "path": str(node.get("path", ""))[:240],
                "summary": str(node.get("summary", ""))[:500],
            })
        if len(matches) >= max(1, min(int(limit), MAX_RESULTS)):
            break
    return {"status": "available", "nodes": matches, "edges": []}
