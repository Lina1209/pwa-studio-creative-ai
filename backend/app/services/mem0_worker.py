"""Consent-fenced, service-role-only Mem0 outbox worker.

The worker is deliberately not mounted as a public API route. Run it from a
private scheduled job/worker process after the migrations and Mem0 service have
been explicitly approved and configured.
"""
from __future__ import annotations

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.mem0_adapter import ASSISTANT_SPACES, Mem0OssAdapter
from app.services.supabase_rest import service_role_headers


class Mem0WorkerError(RuntimeError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code[:64]


class ConsentChanged(RuntimeError):
    """Stop a remote operation when consent no longer matches its event."""


class LeaseLost(RuntimeError):
    """The queue claim expired or was reclaimed by another worker."""


class Mem0OutboxWorker:
    def __init__(self, settings: Settings, adapter: Mem0OssAdapter | None = None):
        self.settings = settings
        self.adapter = adapter or Mem0OssAdapter(settings)
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise Mem0WorkerError("supabase_not_configured")

    def _request(self, method: str, path: str, *, params=None, payload=None):
        try:
            response = httpx.request(
                method,
                f"{self.settings.supabase_url.rstrip('/')}/rest/v1/{path}",
                headers=service_role_headers(
                    self.settings.supabase_service_role_key,
                    prefer="return=representation",
                ),
                params=params,
                json=payload,
                timeout=10.0,
            )
            response.raise_for_status()
            return response.json() if response.content else []
        except httpx.HTTPError as exc:
            raise Mem0WorkerError("supabase_request_failed") from exc

    def _rpc(self, name: str, payload: dict):
        result = self._request("POST", f"rpc/{name}", payload=payload)
        return result

    def _consent(self, user_id: str, assistant_id: str) -> tuple[bool, int]:
        rows = self._rpc("mem0_get_consent_state", {
            "p_user_id": user_id,
            "p_assistant_id": assistant_id,
        })
        if not isinstance(rows, list) or len(rows) != 1:
            raise Mem0WorkerError("consent_state_missing")
        row = rows[0]
        try:
            return row.get("enabled") is True, int(row["consent_version"])
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            raise Mem0WorkerError("consent_state_invalid") from exc

    def _renew_lease(self, event_id: int, claim_token: str):
        renewed = self._rpc("mem0_renew_sync_event", {
            "p_event_id": event_id,
            "p_claim_token": claim_token,
            "p_lease_seconds": 600,
        })
        if renewed is not True:
            raise LeaseLost("claim_lease_lost")

    def _guard(self, user_id: str, assistant_id: str, version: int, *, require_enabled: bool,
               event_id: int, claim_token: str):
        self._renew_lease(event_id, claim_token)
        enabled, current_version = self._consent(user_id, assistant_id)
        if current_version != version or (require_enabled and not enabled):
            raise ConsentChanged("consent_generation_changed")

    def _rows(self, table: str, params: dict) -> list[dict]:
        result = self._request("GET", table, params=params)
        if not isinstance(result, list):
            raise Mem0WorkerError("supabase_invalid_rows")
        return [row for row in result if isinstance(row, dict)]

    def _map_get(self, user_id: str, assistant_id: str, note_id: str, version: int) -> list[dict]:
        result = self._rpc("mem0_get_memory_map", {
            "p_user_id": user_id,
            "p_assistant_id": assistant_id,
            "p_source_note_id": note_id,
            "p_consent_version": version,
        })
        if not isinstance(result, list):
            raise Mem0WorkerError("mapping_lookup_failed")
        return [row for row in result if isinstance(row, dict)]

    def _map_set(self, user_id: str, assistant_id: str, note_id: str, memory_id: str, version: int):
        self._rpc("mem0_set_memory_map", {
            "p_user_id": user_id,
            "p_assistant_id": assistant_id,
            "p_source_note_id": note_id,
            "p_mem0_memory_id": memory_id,
            "p_consent_version": version,
        })

    def _map_delete(self, user_id: str, assistant_id: str, note_id: str, version: int):
        self._rpc("mem0_delete_memory_map", {
            "p_user_id": user_id,
            "p_assistant_id": assistant_id,
            "p_source_note_id": note_id,
            "p_consent_version": version,
        })

    def _map_clear_generation(self, user_id: str, assistant_id: str, version: int):
        self._rpc("mem0_clear_generation_map", {
            "p_user_id": user_id,
            "p_assistant_id": assistant_id,
            "p_consent_version": version,
        })

    @staticmethod
    def _uuid(value: object) -> str:
        try:
            return str(UUID(str(value)))
        except (ValueError, TypeError, AttributeError) as exc:
            raise Mem0WorkerError("invalid_event_identifier") from exc

    @staticmethod
    def _version(payload: dict, key: str = "consent_version") -> int:
        value = payload.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise Mem0WorkerError("invalid_event_generation")
        return value

    def _upsert_one(self, user_id: str, assistant_id: str, note: dict, version: int,
                    event_id: int, claim_token: str):
        note_id = self._uuid(note.get("id"))
        category = note.get("category")
        content = note.get("content")
        if not isinstance(category, str) or not isinstance(content, str) or not content.strip():
            raise Mem0WorkerError("canonical_note_invalid")

        def guard():
            self._guard(user_id, assistant_id, version, require_enabled=True,
                        event_id=event_id, claim_token=claim_token)

        result = self.adapter.upsert_note_idempotent(
            user_id,
            assistant_id,
            note_id,
            content,
            category,
            consent_version=version,
            before_request=guard,
        )
        if not isinstance(result, dict):
            raise Mem0WorkerError("mem0_upsert_empty")
        memory_id = self._uuid(result.get("id"))
        guard()
        self._map_set(user_id, assistant_id, note_id, memory_id, version)

    def _upsert_note_event(self, user_id: str, assistant_id: str, note_id: str, version: int,
                           event_id: int, claim_token: str):
        enabled, current_version = self._consent(user_id, assistant_id)
        if not enabled or current_version != version:
            return "stale_skipped"
        notes = self._rows("assistant_memories", {
            "select": "id,category,content",
            "id": f"eq.{note_id}",
            "user_id": f"eq.{user_id}",
            "assistant_id": f"eq.{assistant_id}",
            "limit": "1",
        })
        if not notes:
            return "canonical_note_missing"
        self._upsert_one(user_id, assistant_id, notes[0], version, event_id, claim_token)
        return "synced"

    def _sync_namespace(self, user_id: str, assistant_id: str, version: int,
                        event_id: int, claim_token: str):
        enabled, current_version = self._consent(user_id, assistant_id)
        if not enabled or current_version != version:
            return "stale_skipped"
        # Bounded keyset pagination: never silently mark a partial namespace
        # rebuild complete. UUID ordering is stable and avoids offset drift.
        notes: list[dict] = []
        cursor: str | None = None
        page_size = 250
        max_notes = 5000
        while True:
            params = {
                "select": "id,category,content",
                "user_id": f"eq.{user_id}",
                "assistant_id": f"eq.{assistant_id}",
                "order": "id.asc",
                "limit": str(page_size),
            }
            if cursor is not None:
                params["id"] = f"gt.{cursor}"
            page = self._rows("assistant_memories", params)
            if not page:
                break
            for note in page:
                note_id = self._uuid(note.get("id"))
                notes.append(note)
                if len(notes) > max_notes:
                    raise Mem0WorkerError("namespace_sync_limit_exceeded")
                cursor = note_id
            if len(page) < page_size:
                break
        canonical_ids = {self._uuid(note.get("id")) for note in notes}
        for note in notes:
            self._upsert_one(user_id, assistant_id, note, version, event_id, claim_token)

        # Reconcile remote records left behind by interrupted or earlier syncs.
        def guard():
            self._guard(user_id, assistant_id, version, require_enabled=True,
                        event_id=event_id, claim_token=claim_token)

        remote_rows = self.adapter.list_memories(
            user_id, assistant_id, consent_version=version, before_request=guard
        )
        for row in remote_rows:
            metadata = row.get("metadata")
            if not isinstance(metadata, dict):
                continue
            source_note_id = metadata.get("source_note_id")
            if not isinstance(source_note_id, str) or source_note_id in canonical_ids:
                continue
            try:
                orphan_note_id = self._uuid(source_note_id)
                memory_id = self._uuid(row.get("id"))
            except Mem0WorkerError:
                continue
            self.adapter.delete_memory(
                user_id, assistant_id, memory_id, consent_version=version, before_request=guard
            )
            self._map_delete(user_id, assistant_id, orphan_note_id, version)
        return "namespace_synced"

    def _delete_note(self, user_id: str, assistant_id: str, note_id: str, version: int,
                     event_id: int, claim_token: str):
        enabled, current_version = self._consent(user_id, assistant_id)
        if not enabled or current_version != version:
            return "stale_skipped"

        def guard():
            self._guard(user_id, assistant_id, version, require_enabled=True,
                        event_id=event_id, claim_token=claim_token)

        mapped = self._map_get(user_id, assistant_id, note_id, version)
        memory_ids = {
            self._uuid(row["mem0_memory_id"])
            for row in mapped if row.get("mem0_memory_id")
        }
        # Repair an interrupted add-before-map window by matching immutable source ID.
        remote_rows = self.adapter.list_memories(
            user_id, assistant_id, consent_version=version, before_request=guard
        )
        for row in remote_rows:
            metadata = row.get("metadata")
            if isinstance(metadata, dict) and metadata.get("source_note_id") == note_id:
                if row.get("id"):
                    memory_ids.add(self._uuid(row["id"]))
        for memory_id in sorted(memory_ids):
            self.adapter.delete_memory(
                user_id, assistant_id, memory_id, consent_version=version, before_request=guard
            )
        self._map_delete(user_id, assistant_id, note_id, version)
        return "note_deleted"

    def _delete_namespace(self, user_id: str, assistant_id: str, payload: dict,
                          event_id: int, claim_token: str):
        event_version = self._version(payload, "consent_version")
        target_version = self._version(payload, "target_consent_version")
        if target_version + 1 != event_version:
            raise Mem0WorkerError("invalid_namespace_delete_generation")
        _, current_version = self._consent(user_id, assistant_id)
        if current_version < event_version:
            raise Mem0WorkerError("future_namespace_delete_generation")

        def guard():
            self._renew_lease(event_id, claim_token)
            _, latest_version = self._consent(user_id, assistant_id)
            # A delayed old opt-out may delete only its own old generation namespace.
            if latest_version < event_version:
                raise ConsentChanged("consent_generation_changed")

        self.adapter.delete_namespace(
            user_id, assistant_id, consent_version=target_version,
            before_request=guard,
        )
        self._map_clear_generation(user_id, assistant_id, target_version)
        return "old_generation_deleted"

    def _process_event(self, event: dict, event_id: int, claim_token: str) -> str:
        user_id = self._uuid(event.get("user_id"))
        assistant_id = event.get("assistant_id")
        if assistant_id not in ASSISTANT_SPACES:
            raise Mem0WorkerError("invalid_assistant_space")
        event_type = event.get("event_type")
        payload = event.get("payload") if isinstance(event.get("payload"), dict) else {}

        if event_type == "delete_namespace":
            return self._delete_namespace(user_id, assistant_id, payload, event_id, claim_token)

        version = self._version(payload)
        if event_type == "sync_namespace":
            return self._sync_namespace(user_id, assistant_id, version, event_id, claim_token)

        note_id = self._uuid(event.get("source_note_id"))
        if event_type == "upsert_note":
            return self._upsert_note_event(user_id, assistant_id, note_id, version, event_id, claim_token)
        if event_type == "delete_note":
            return self._delete_note(user_id, assistant_id, note_id, version, event_id, claim_token)
        raise Mem0WorkerError("unknown_event_type")

    def _settle_complete(self, event_id: int, claim_token: str) -> bool:
        result = self._rpc("mem0_complete_sync_event", {
            "p_event_id": event_id,
            "p_claim_token": claim_token,
        })
        return result is True

    def _settle_fail(self, event_id: int, claim_token: str, code: str):
        self._rpc("mem0_fail_sync_event", {
            "p_event_id": event_id,
            "p_claim_token": claim_token,
            "p_error_code": code[:64],
        })

    def process_batch(self, *, limit: int = 1, lease_seconds: int = 600) -> dict:
        if not self.adapter.ready:
            return {"claimed": 0, "completed": 0, "retried": 0, "disabled": True}
        if not 1 <= limit <= 50 or not 10 <= lease_seconds <= 600:
            raise ValueError("Worker claim bounds are outside the supported range.")

        claimed = self._rpc("mem0_claim_sync_events", {
            "p_limit": limit,
            "p_lease_seconds": lease_seconds,
        })
        if not isinstance(claimed, list):
            raise Mem0WorkerError("claim_response_invalid")

        completed = retried = stale_claims = 0
        outcomes: dict[str, int] = {}
        for event in claimed:
            if not isinstance(event, dict):
                retried += 1
                continue
            try:
                event_id = int(event["id"])
                claim_token = str(UUID(str(event["claim_token"])))
                try:
                    outcome = self._process_event(event, event_id, claim_token)
                except ConsentChanged:
                    outcome = "stale_skipped"
                if self._settle_complete(event_id, claim_token):
                    completed += 1
                    outcomes[outcome] = outcomes.get(outcome, 0) + 1
                else:
                    stale_claims += 1
            except LeaseLost:
                stale_claims += 1
            except Exception as exc:
                try:
                    event_id = int(event["id"])
                    claim_token = str(UUID(str(event["claim_token"])))
                    code = exc.code if isinstance(exc, Mem0WorkerError) else (
                        "mem0_unavailable" if isinstance(exc, HTTPException) else "worker_error"
                    )
                    self._settle_fail(event_id, claim_token, code)
                    retried += 1
                except Exception:
                    # Do not leak event contents, provider bodies, or credentials.
                    retried += 1

        return {
            "claimed": len(claimed),
            "completed": completed,
            "retried": retried,
            "stale_claims": stale_claims,
            "outcomes": outcomes,
        }
