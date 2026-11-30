"""Service-role PostgREST adapter for generated-media ingestion.

Implements the contracts proposed in SQL 0016. It is deliberately not wired
into FastAPI or a worker; do not instantiate it until the proposal is reviewed
and applied to an approved non-production environment.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx

from app.core.config import Settings
from app.services.generation_media_ingestion import (
    CommitOutcomeUnknown,
    CommitRejected,
    GenerationJobBinding,
    IngestedAsset,
    WorkerLeaseLost,
)
from app.services.media_upload_service import ALLOWED_TYPES, BUCKET
from app.services.generation_private_storage import _validated_path


class GenerationMediaRepositoryError(RuntimeError):
    """Sanitized repository failure; never contains upstream response text."""


class _RPCFailure(Exception):
    def __init__(self, status_code: int, error_code: str | None):
        self.status_code = status_code
        self.error_code = error_code


class SupabaseGenerationIngestionRepository:
    """Narrow server-only adapter for job binding, atomic commit, and cleanup."""

    def __init__(self, settings: Settings):
        self._settings = settings

    def _base_url(self) -> str:
        base = self._settings.supabase_url
        key = self._settings.supabase_service_role_key
        if not base or not key:
            raise GenerationMediaRepositoryError("generation_media_repository_not_configured")
        return base.rstrip("/")

    def _headers(self) -> dict[str, str]:
        key = self._settings.supabase_service_role_key
        if not key:
            raise GenerationMediaRepositoryError("generation_media_repository_not_configured")
        headers = {
            "apikey": key,
            "Accept": "application/json",
        }
        # Legacy service_role keys are JWTs. New secret keys are sent as apikey
        # only; never synthesize or expose a browser credential.
        if key.startswith("eyJ"):
            headers["Authorization"] = "Bearer " + key
        return headers

    def _request(self, method: str, path: str, *, params: dict | None = None,
                 payload: dict | None = None) -> Any:
        url = self._base_url() + path
        headers = self._headers()
        if payload is not None:
            headers["Content-Type"] = "application/json"
        try:
            with httpx.Client(
                timeout=httpx.Timeout(10.0, connect=3.0),
                follow_redirects=False,
            ) as client:
                response = client.request(
                    method, url, params=params, json=payload, headers=headers
                )
                try:
                    response.raise_for_status()
                except httpx.HTTPStatusError as exc:
                    code = None
                    try:
                        body = response.json()
                        if isinstance(body, dict) and isinstance(body.get("code"), str):
                            code = body["code"][:20]
                    except ValueError:
                        pass
                    raise _RPCFailure(response.status_code, code) from exc
                if response.status_code == 204:
                    return None
                return response.json()
        except _RPCFailure:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_repository_unavailable"
            ) from exc

    @staticmethod
    def _parse_uuid(value: Any) -> UUID:
        if not isinstance(value, str):
            raise ValueError("uuid_invalid")
        return UUID(value)

    def get_current_binding(
        self, job_id: UUID, attempt: int, lease_token: UUID
    ) -> GenerationJobBinding:
        if not isinstance(job_id, UUID) or not isinstance(lease_token, UUID):
            raise ValueError("generation_job_identity_invalid")
        if not isinstance(attempt, int) or isinstance(attempt, bool) or not 1 <= attempt <= 8:
            raise ValueError("generation_job_attempt_invalid")

        try:
            rows = self._request(
                "GET",
                "/rest/v1/generation_jobs",
                params={
                    "select": "id,user_id,project_id,attempt_count,lease_token,status,lease_expires_at",
                    "id": "eq." + str(job_id),
                    "status": "eq.running",
                    "attempt_count": "eq." + str(attempt),
                    "lease_token": "eq." + str(lease_token),
                    "limit": "2",
                },
            )
        except _RPCFailure as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_binding_lookup_failed"
            ) from exc

        if not isinstance(rows, list):
            raise GenerationMediaRepositoryError("generation_media_binding_response_invalid")
        if not rows:
            raise WorkerLeaseLost("worker_lease_lost")
        if len(rows) != 1 or not isinstance(rows[0], dict):
            raise GenerationMediaRepositoryError("generation_media_binding_response_invalid")

        row = rows[0]
        try:
            row_job = self._parse_uuid(row["id"])
            owner = self._parse_uuid(row["user_id"])
            project = self._parse_uuid(row["project_id"]) if row.get("project_id") else None
            row_attempt = row["attempt_count"]
            row_token = self._parse_uuid(row["lease_token"])
            expiry = datetime.fromisoformat(str(row["lease_expires_at"]).replace("Z", "+00:00"))
            if expiry.tzinfo is None:
                raise ValueError("lease_expiry_timezone_missing")
        except (KeyError, TypeError, ValueError) as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_binding_response_invalid"
            ) from exc

        if (
            row_job != job_id
            or row_attempt != attempt
            or isinstance(row_attempt, bool)
            or row_token != lease_token
            or row.get("status") != "running"
            or expiry.astimezone(timezone.utc) <= datetime.now(timezone.utc)
        ):
            raise WorkerLeaseLost("worker_lease_lost")

        return GenerationJobBinding(
            job_id=row_job,
            owner_id=owner,
            project_id=project,
            attempt=row_attempt,
            lease_token=row_token,
        )

    def get_committed_asset(
        self, job_id: UUID, attempt: int, lease_token: UUID
    ) -> IngestedAsset | None:
        """Resolve a completed result after a worker lost the commit response."""
        if not isinstance(job_id, UUID) or not isinstance(lease_token, UUID):
            raise ValueError("generation_job_identity_invalid")
        if not isinstance(attempt, int) or isinstance(attempt, bool) or not 1 <= attempt <= 8:
            raise ValueError("generation_job_attempt_invalid")
        try:
            jobs = self._request(
                "GET",
                "/rest/v1/generation_jobs",
                params={
                    "select": "id,user_id,project_id,status,attempt_count,result_asset_id",
                    "id": "eq." + str(job_id),
                    "limit": "2",
                },
            )
        except _RPCFailure as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_receipt_lookup_failed"
            ) from exc
        if not isinstance(jobs, list):
            raise GenerationMediaRepositoryError("generation_media_receipt_response_invalid")
        if not jobs:
            return None
        if len(jobs) != 1 or not isinstance(jobs[0], dict):
            raise GenerationMediaRepositoryError("generation_media_receipt_response_invalid")
        job = jobs[0]
        try:
            if self._parse_uuid(job["id"]) != job_id:
                raise ValueError("job_identity_invalid")
            if job.get("status") != "succeeded" or job.get("attempt_count") != attempt:
                return None
            owner_id = self._parse_uuid(job["user_id"])
            project_id = self._parse_uuid(job["project_id"]) if job.get("project_id") else None
            asset_id = self._parse_uuid(job["result_asset_id"]) if job.get("result_asset_id") else None
        except (KeyError, TypeError, ValueError) as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_receipt_response_invalid"
            ) from exc
        if asset_id is None:
            return None

        # The legacy media_assets.metadata field is writable by an authenticated
        # owner under existing RLS. Never treat matching metadata as proof that
        # an asset is the canonical result for a generation job. Resolve the
        # private server-only receipt mapping first.
        try:
            mappings = self._request(
                "GET",
                "/rest/v1/generation_media_asset_commits",
                params={
                    "select": "job_id,asset_id,owner_id,project_id,job_attempt,file_name,file_type,size_bytes,sha256,category,schema_version",
                    "job_id": "eq." + str(job_id),
                    "asset_id": "eq." + str(asset_id),
                    "owner_id": "eq." + str(owner_id),
                    "limit": "2",
                },
            )
        except _RPCFailure as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_receipt_lookup_failed"
            ) from exc
        if not isinstance(mappings, list) or len(mappings) != 1 or not isinstance(mappings[0], dict):
            raise GenerationMediaRepositoryError("generation_media_canonical_mapping_missing")
        mapping = mappings[0]
        try:
            mapping_project = self._parse_uuid(mapping["project_id"]) if mapping.get("project_id") else None
            mapping_type = mapping.get("file_type")
            mapping_size = mapping.get("size_bytes")
            mapping_version = mapping.get("schema_version")
            if (
                self._parse_uuid(mapping["job_id"]) != job_id
                or self._parse_uuid(mapping["asset_id"]) != asset_id
                or self._parse_uuid(mapping["owner_id"]) != owner_id
                or mapping_project != project_id
                or mapping.get("job_attempt") != attempt
                or isinstance(mapping.get("job_attempt"), bool)
                or not isinstance(mapping_type, str)
                or mapping_type not in ALLOWED_TYPES
                or not isinstance(mapping_size, int)
                or isinstance(mapping_size, bool)
                or not 1 <= mapping_size <= 50 * 1024 * 1024
                or mapping.get("file_name") != f"generated-{str(job_id)[:8]}.{ALLOWED_TYPES[mapping_type][0]}"
                or not isinstance(mapping.get("sha256"), str)
                or len(mapping["sha256"]) != 64
                or any(ch not in "0123456789abcdef" for ch in mapping["sha256"])
                or mapping.get("category") != ALLOWED_TYPES[mapping_type][1]
                or not isinstance(mapping_version, int)
                or isinstance(mapping_version, bool)
                or mapping_version != 1
            ):
                raise ValueError("canonical_mapping_invalid")
        except (KeyError, TypeError, ValueError) as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_canonical_mapping_invalid"
            ) from exc

        try:
            assets = self._request(
                "GET",
                "/rest/v1/media_assets",
                params={
                    "select": "id,owner_id,project_id,file_name,file_type,created_at,metadata",
                    "id": "eq." + str(asset_id),
                    "owner_id": "eq." + str(owner_id),
                    "limit": "2",
                },
            )
        except _RPCFailure as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_receipt_lookup_failed"
            ) from exc
        if not isinstance(assets, list) or len(assets) != 1 or not isinstance(assets[0], dict):
            raise GenerationMediaRepositoryError("generation_media_receipt_asset_missing")
        row = assets[0]
        try:
            if self._parse_uuid(row["id"]) != asset_id:
                raise ValueError("asset_identity_invalid")
            if self._parse_uuid(row["owner_id"]) != owner_id:
                raise ValueError("asset_owner_invalid")
            row_project = self._parse_uuid(row["project_id"]) if row.get("project_id") else None
            file_type = row["file_type"]
            allowed = ALLOWED_TYPES.get(file_type)
            metadata = row["metadata"]
            file_name = row["file_name"]
            if (
                row_project != project_id
                or allowed is None
                or not isinstance(metadata, dict)
                or metadata.get("source") != "generation"
                or metadata.get("generation_job_id") != str(job_id)
                or metadata.get("job_attempt") != attempt
                or isinstance(metadata.get("job_attempt"), bool)
                or metadata.get("moderation_status") != "pending"
                or metadata.get("category") != allowed[1]
                or not isinstance(metadata.get("schema_version"), int)
                or isinstance(metadata.get("schema_version"), bool)
                or metadata.get("schema_version") != 1
                or file_type != mapping["file_type"]
                or file_name != mapping["file_name"]
                or metadata.get("sha256") != mapping["sha256"]
                or metadata.get("size_bytes") != mapping["size_bytes"]
                or metadata.get("category") != mapping["category"]
                or not isinstance(metadata.get("size_bytes"), int)
                or isinstance(metadata.get("size_bytes"), bool)
                or not 1 <= metadata["size_bytes"] <= 50 * 1024 * 1024
                or not isinstance(metadata.get("sha256"), str)
                or len(metadata["sha256"]) != 64
                or any(ch not in "0123456789abcdef" for ch in metadata["sha256"])
                or not isinstance(file_name, str)
                or file_name != f"generated-{str(job_id)[:8]}.{allowed[0]}"
            ):
                raise ValueError("canonical_asset_invalid")
            created_at = row.get("created_at")
            if created_at is not None and not isinstance(created_at, str):
                raise ValueError("asset_created_at_invalid")
        except (KeyError, TypeError, ValueError) as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_receipt_asset_invalid"
            ) from exc

        return IngestedAsset(
            asset_id=asset_id,
            owner_id=owner_id,
            project_id=row_project,
            file_name=file_name,
            file_type=file_type,
            size_bytes=metadata["size_bytes"],
            sha256=metadata["sha256"],
            created_at=created_at,
            reused_existing=True,
        )

    def commit_asset_if_lease_current(
        self,
        binding: GenerationJobBinding,
        *,
        object_path: str,
        file_name: str,
        file_type: str,
        size_bytes: int,
        sha256: str,
    ) -> tuple[IngestedAsset, bool]:
        if not isinstance(binding, GenerationJobBinding):
            raise ValueError("generation_job_binding_invalid")
        allowed = ALLOWED_TYPES.get(file_type)
        if allowed is None:
            raise ValueError("generated_media_type_invalid")
        extension, category = allowed
        if file_name != f"generated-{str(binding.job_id)[:8]}.{extension}":
            raise ValueError("generated_media_filename_invalid")
        validated_path = _validated_path(BUCKET, object_path, file_type)
        if not validated_path.startswith(f"{binding.owner_id}/generated/"):
            raise ValueError("generated_media_owner_path_mismatch")
        if (
            not isinstance(size_bytes, int) or isinstance(size_bytes, bool)
            or not 1 <= size_bytes <= 50 * 1024 * 1024
            or not isinstance(sha256, str)
            or len(sha256) != 64
            or any(ch not in "0123456789abcdef" for ch in sha256)
        ):
            raise ValueError("generated_media_integrity_invalid")

        try:
            rows = self._request(
                "POST",
                "/rest/v1/rpc/commit_generation_media_asset",
                payload={
                    "p_job_id": str(binding.job_id),
                    "p_attempt": binding.attempt,
                    "p_lease_token": str(binding.lease_token),
                    "p_object_path": object_path,
                    "p_file_name": file_name,
                    "p_file_type": file_type,
                    "p_size_bytes": size_bytes,
                    "p_sha256": sha256,
                },
            )
        except _RPCFailure as exc:
            if exc.error_code == "55000":
                raise WorkerLeaseLost("worker_lease_lost") from exc
            if 400 <= exc.status_code < 500:
                raise CommitRejected("generation_media_commit_rejected") from exc
            raise CommitOutcomeUnknown("generation_media_commit_outcome_unknown") from exc
        except GenerationMediaRepositoryError as exc:
            raise CommitOutcomeUnknown("generation_media_commit_outcome_unknown") from exc

        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise CommitOutcomeUnknown("generation_media_commit_response_invalid")
        row = rows[0]
        try:
            asset_id = self._parse_uuid(row["asset_id"])
            owner_id = self._parse_uuid(row["owner_id"])
            project_id = self._parse_uuid(row["project_id"]) if row.get("project_id") else None
            returned_name = row["file_name"]
            returned_type = row["file_type"]
            created = row["created"]
            metadata = row["metadata"]
            if (
                not isinstance(returned_name, str)
                or returned_type not in ALLOWED_TYPES
                or not isinstance(created, bool)
                or not isinstance(metadata, dict)
                or metadata.get("source") != "generation"
                or metadata.get("generation_job_id") != str(binding.job_id)
                or metadata.get("moderation_status") != "pending"
                or metadata.get("category") != ALLOWED_TYPES[returned_type][1]
                or not isinstance(metadata.get("size_bytes"), int)
                or isinstance(metadata.get("size_bytes"), bool)
                or not 1 <= metadata["size_bytes"] <= 50 * 1024 * 1024
                or not isinstance(metadata.get("sha256"), str)
                or len(metadata["sha256"]) != 64
                or any(ch not in "0123456789abcdef" for ch in metadata["sha256"])
                or not isinstance(metadata.get("job_attempt"), int)
                or isinstance(metadata.get("job_attempt"), bool)
                or not 1 <= metadata["job_attempt"] <= 8
                or not isinstance(metadata.get("schema_version"), int)
                or isinstance(metadata.get("schema_version"), bool)
                or metadata.get("schema_version") != 1
                or (created and (
                    metadata.get("sha256") != sha256
                    or metadata.get("size_bytes") != size_bytes
                    or metadata.get("job_attempt") != binding.attempt
                ))
            ):
                raise ValueError("asset_receipt_invalid")
            created_at = row.get("created_at")
            if created_at is not None and not isinstance(created_at, str):
                raise ValueError("asset_created_at_invalid")
        except (KeyError, TypeError, ValueError) as exc:
            raise CommitOutcomeUnknown(
                "generation_media_commit_response_invalid"
            ) from exc

        asset = IngestedAsset(
            asset_id=asset_id,
            owner_id=owner_id,
            project_id=project_id,
            file_name=returned_name,
            file_type=returned_type,
            size_bytes=metadata["size_bytes"],
            sha256=metadata["sha256"],
            created_at=created_at,
            reused_existing=not created,
        )
        if (
            owner_id != binding.owner_id
            or project_id != binding.project_id
            or returned_name != f"generated-{str(binding.job_id)[:8]}.{ALLOWED_TYPES[returned_type][0]}"
        ):
            raise CommitOutcomeUnknown("generation_media_commit_binding_mismatch")
        return asset, created

    def record_orphan_cleanup(
        self, *, owner_id: UUID, object_path: str, reason: str
    ) -> None:
        if not isinstance(owner_id, UUID):
            raise ValueError("cleanup_owner_invalid")
        validated_path = _validated_path(BUCKET, object_path)
        if not validated_path.startswith(f"{owner_id}/generated/"):
            raise ValueError("cleanup_owner_path_mismatch")
        allowed_reasons = {
            "worker_lease_lost", "media_record_failed",
            "duplicate_job_output", "asset_binding_mismatch",
        }
        if reason not in allowed_reasons:
            raise ValueError("cleanup_reason_invalid")
        try:
            result = self._request(
                "POST",
                "/rest/v1/rpc/enqueue_generation_media_cleanup",
                payload={
                    "p_owner_id": str(owner_id),
                    "p_object_path": object_path,
                    "p_reason_code": reason,
                },
            )
            self._parse_uuid(result)
        except _RPCFailure as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_cleanup_enqueue_failed"
            ) from exc
        except (TypeError, ValueError) as exc:
            raise GenerationMediaRepositoryError(
                "generation_media_cleanup_enqueue_response_invalid"
            ) from exc
