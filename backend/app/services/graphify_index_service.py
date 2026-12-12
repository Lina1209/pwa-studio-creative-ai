"""Read-only adapter for a versioned Graphify JSON artifact.

Graphify's CI code graph is not a runtime MCP server. This adapter exposes a
small, bounded query surface only when a trusted artifact path is configured.
"""
from __future__ import annotations

import base64
import gzip
import io
import json
from pathlib import Path


MAX_INDEX_BYTES = 2_000_000
MAX_RESULTS = 8


def search_graphify_index(path: str | None, query: str, *, limit: int = MAX_RESULTS) -> dict:
    if not path:
        return {"status": "not_configured", "nodes": [], "edges": []}
    index_path = Path(path)
    try:
        if not index_path.is_file() or index_path.stat().st_size > MAX_INDEX_BYTES:
            return {"status": "unavailable", "nodes": [], "edges": []}
        raw = index_path.read_bytes()
        if index_path.name.endswith(".b64"):
            compressed = base64.b64decode(raw, validate=True)
            with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode="rb") as stream:
                raw = stream.read(MAX_INDEX_BYTES + 1)
        if len(raw) > MAX_INDEX_BYTES:
            return {"status": "unavailable", "nodes": [], "edges": []}
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {"status": "unavailable", "nodes": [], "edges": []}
    if not isinstance(payload, dict) or not isinstance(payload.get("nodes"), list):
        return {"status": "invalid_index", "nodes": [], "edges": []}

    terms = {part.lower() for part in query.split() if len(part) > 2}
    raw_nodes = [node for node in payload["nodes"] if isinstance(node, dict)]
    by_id = {str(node.get("id")): node for node in raw_nodes if node.get("id") is not None}
    matches = []
    matched_ids = set()
    for node in raw_nodes:
        metadata = node.get("metadata") if isinstance(node.get("metadata"), dict) else {}
        label = str(node.get("label") or node.get("name") or "")
        source_file = str(node.get("source_file") or node.get("path") or "")
        summary = str(
            node.get("summary")
            or node.get("community_name")
            or metadata.get("type_path")
            or node.get("file_type")
            or ""
        )
        haystack = " ".join((label, source_file, summary, str(node.get("id", "")))).lower()
        if not terms or any(term in haystack for term in terms):
            node_id = str(node.get("id", ""))
            matched_ids.add(node_id)
            matches.append({
                "name": label[:120],
                "path": source_file[:240],
                "summary": summary[:500],
                "community": str(node.get("community_name", ""))[:120],
                "source_location": str(node.get("source_location", ""))[:80],
            })
        if len(matches) >= max(1, min(int(limit), MAX_RESULTS)):
            break

    raw_edges = payload.get("links") if isinstance(payload.get("links"), list) else payload.get("edges", [])
    relations = []
    for edge in raw_edges:
        if not isinstance(edge, dict):
            continue
        source_id, target_id = str(edge.get("source", "")), str(edge.get("target", ""))
        if source_id not in matched_ids and target_id not in matched_ids:
            continue
        source_node, target_node = by_id.get(source_id, {}), by_id.get(target_id, {})
        relations.append({
            "source": str(source_node.get("label") or source_id)[:120],
            "target": str(target_node.get("label") or target_id)[:120],
            "relation": str(edge.get("relation") or edge.get("type") or "")[:80],
            "source_file": str(edge.get("source_file", ""))[:240],
        })
        if len(relations) >= 16:
            break
    return {"status": "available", "nodes": matches, "edges": relations}
