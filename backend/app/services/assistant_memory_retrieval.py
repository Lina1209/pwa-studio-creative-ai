"""Consent-gated semantic retrieval from Mem0 with canonical Supabase fallback.

Supabase remains the source of truth. Mem0 is only a derived search index; its
results are accepted only for the active assistant and consent generation.
"""
from __future__ import annotations

import logging
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.services.mem0_adapter import Mem0OssAdapter
from app.services.memory_service import list_enabled_memory_notes
from app.services.supabase_rest import service_role_headers

logger = logging.getLogger(__name__)
MAX_CONTEXT_ITEMS = 8
MAX_CONTEXT_CHARS = 6000


class ConsentChanged(RuntimeError):
    pass


def _consent_state(settings, user_id: str, assistant_id: str) -> tuple[bool, int]:
    response = httpx.get(
        f"{settings.supabase_url.rstrip('/')}/rest/v1/assistant_memory_settings",
        headers=service_role_headers(settings.supabase_service_role_key),
        params={
            "select": "enabled,mem0_consent_version",
            "user_id": f"eq.{str(UUID(user_id))}",
            "assistant_id": f"eq.{assistant_id}",
            "limit": "1",
        },
        timeout=5.0,
    )
    response.raise_for_status()
    rows = response.json()
    if not isinstance(rows, list) or len(rows) != 1:
        return False, 0
    row = rows[0]
    enabled = row.get("enabled") is True
    version = row.get("mem0_consent_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 0:
        return False, 0
    return enabled, version


def retrieve_assistant_memory_context(
    settings, user_id: str, assistant_id: str, query: str
) -> list[dict[str, str]]:
    """Return only user-approved, generation-matched notes for one assistant."""
    canonical_fallback = lambda: list_enabled_memory_notes(settings, user_id, assistant_id)
    if not getattr(settings, "mem0_enabled", False):
        return canonical_fallback()

    version: int | None = None

    def guard() -> None:
        if version is None:
            raise ConsentChanged("memory_consent_not_verified")
        current_enabled, current_version = _consent_state(settings, user_id, assistant_id)
        if not current_enabled or current_version != version:
            raise ConsentChanged("memory_consent_changed")

    def fallback_if_consent_is_current() -> list[dict[str, str]]:
        # A Mem0 outage must not turn an earlier consent check into a stale
        # authorization for canonical-memory fallback.
        guard()
        return canonical_fallback()

    try:
        enabled, current_version = _consent_state(settings, user_id, assistant_id)
        if not enabled:
            return []
        version = current_version

        adapter = Mem0OssAdapter(settings)
        if not adapter.ready:
            return fallback_if_consent_is_current()

        rows = adapter.search(
            user_id, assistant_id, query,
            limit=MAX_CONTEXT_ITEMS,
            consent_version=version,
            before_request=guard,
        )

        accepted: list[dict[str, str]] = []
        total_chars = 0
        for row in rows:
            metadata = row.get("metadata")
            if not isinstance(metadata, dict):
                continue
            if metadata.get("source") != "pwa_studio_manual_note":
                continue
            if metadata.get("consent_version") != version:
                continue
            content = row.get("memory") or row.get("text") or row.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            category = metadata.get("category")
            category = category if isinstance(category, str) else "other"
            content = content.strip()
            remaining = MAX_CONTEXT_CHARS - total_chars
            if remaining <= 0:
                break
            content = content[:remaining]
            accepted.append({"category": category, "content": content})
            total_chars += len(content)
            if len(accepted) >= MAX_CONTEXT_ITEMS:
                break

        # Re-check AFTER the remote response and immediately before returning
        # remote context. Consent may have been revoked while the request ran.
        guard()
        if accepted:
            return accepted

        # A newly enabled namespace may not have finished its outbox sync yet.
        # Canonical fallback is permitted only while the same consent generation
        # is still active.
        return fallback_if_consent_is_current()
    except ConsentChanged:
        # Never return remote or canonical memory after a concurrent opt-out.
        return []
    except (HTTPException, httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        logger.warning(
            "Mem0 retrieval unavailable for %s; checking consent before fallback: %s",
            assistant_id, type(exc).__name__,
        )
        try:
            return fallback_if_consent_is_current()
        except ConsentChanged:
            return []
        except (HTTPException, httpx.HTTPError, ValueError, TypeError, KeyError) as consent_error:
            logger.warning(
                "Memory consent could not be re-verified for %s: %s",
                assistant_id, type(consent_error).__name__,
            )
            return []
