"""Private generated-output ingestion service.

This module is deliberately dependency-injected and is not wired to an API route
or background worker. The repository adapter MUST atomically verify the current
generation worker lease and enforce one asset per generation job before this
service can be enabled. No live Supabase RPC for that contract is deployed yet.
"""
from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from typing import BinaryIO, Iterable, Protocol
from uuid import UUID, uuid4

from app.core.config import Settings
from app.services.media_upload_service import (
    ALLOWED_TYPES,
    BUCKET,
    MAX_UPLOAD_BYTES,
    _validate_signature,
)

logger = logging.getLogger(__name__)
CHUNK_SIZE = 1024 * 1024


class IngestionRejected(Exception):
    """A safe, non-sensitive ingestion rejection."""


class WorkerLeaseLost(IngestionRejected):
    """The worker no longer owns the current job lease."""


class CommitRejected(IngestionRejected):
    """The database definitively rejected the media commit before committing."""


class CommitOutcomeUnknown(IngestionRejected):
    """The commit may have succeeded; never delete its uploaded object blindly."""


@dataclass(frozen=True)
class GenerationJobBinding:
    job_id: UUID
    owner_id: UUID
    project_id: UUID | None
    attempt: int
    lease_token: UUID


@dataclass(frozen=True)
class GeneratedOutput:
    """Trusted worker handoff; never construct directly from browser JSON."""

    job_id: UUID
    attempt: int
    lease_token: UUID
    file_obj: BinaryIO
    declared_content_type: str


@dataclass(frozen=True)
class IngestedAsset:
    asset_id: UUID
    owner_id: UUID
    project_id: UUID | None
    file_name: str
    file_type: str
    size_bytes: int
    sha256: str
    created_at: str | None
    reused_existing: bool = False

    def browser_receipt(self) -> dict:
        """Safe fields only: no bucket, path, provider URL, or raw metadata."""
        return {
            "id": str(self.asset_id),
            "project_id": str(self.project_id) if self.project_id else None,
            "file_name": self.file_name,
            "file_type": self.file_type,
            "created_at": self.created_at,
            "metadata": {
                "size_bytes": self.size_bytes,
                "category": ALLOWED_TYPES[self.file_type][1],
                "moderation_status": "pending",
            },
        }


class GenerationIngestionRepository(Protocol):
    def get_current_binding(self, job_id: UUID, attempt: int, lease_token: UUID) -> GenerationJobBinding:
        """Return immutable job owner/project only if this exact lease is current."""

    def get_committed_asset(
        self, job_id: UUID, attempt: int, lease_token: UUID
    ) -> IngestedAsset | None:
        """Reconcile a lost commit response using the canonical owner-bound result asset."""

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
        """Atomically insert one job asset under current lease.

        Return (asset, created). Must enforce one asset per job with a database
        uniqueness/idempotency primitive, not an application-only preflight.
        A stale lease must raise WorkerLeaseLost. Existing job asset returns
        (existing_asset, False) without changing its owner or object.
        """

    def record_orphan_cleanup(self, *, owner_id: UUID, object_path: str, reason: str) -> None:
        """Durably enqueue cleanup of this exact validated object key."""


class PrivateStorageWriter(Protocol):
    def upload(self, *, bucket: str, object_path: str, content_type: str,
               size_bytes: int, chunks: Iterable[bytes]) -> None:
        """Create a new object without upsert; collision must fail."""

    def delete(self, *, bucket: str, object_path: str) -> None:
        """Delete exactly one object; never delete by prefix."""


def _sha256_and_validate(file_obj: BinaryIO, content_type: str) -> tuple[int, str, str]:
    if content_type not in ALLOWED_TYPES:
        raise IngestionRejected("generated_output_type_rejected")
    try:
        file_obj.seek(0, 2)
        size = file_obj.tell()
        file_obj.seek(0)
    except (AttributeError, OSError) as exc:
        raise IngestionRejected("generated_output_not_seekable") from exc
    if not isinstance(size, int) or size < 1:
        raise IngestionRejected("generated_output_empty")
    if size > MAX_UPLOAD_BYTES:
        raise IngestionRejected("generated_output_too_large")
    try:
        _validate_signature(file_obj, content_type)
        digest = hashlib.sha256()
        counted = 0
        while True:
            chunk = file_obj.read(CHUNK_SIZE)
            if not chunk:
                break
            counted += len(chunk)
            if counted > MAX_UPLOAD_BYTES:
                raise IngestionRejected("generated_output_too_large")
            digest.update(chunk)
        if counted != size:
            raise IngestionRejected("generated_output_size_changed")
        file_obj.seek(0)
    except IngestionRejected:
        raise
    except Exception as exc:
        raise IngestionRejected("generated_output_invalid") from exc
    extension, category = ALLOWED_TYPES[content_type]
    return size, digest.hexdigest(), extension


def _chunks(file_obj: BinaryIO) -> Iterable[bytes]:
    file_obj.seek(0)
    while True:
        chunk = file_obj.read(CHUNK_SIZE)
        if not chunk:
            break
        yield chunk


def _generated_name(job_id: UUID, extension: str) -> str:
    # Provider-supplied filenames are intentionally ignored.
    return f"generated-{str(job_id)[:8]}.{extension}"


def ingest_generated_output(
    settings: Settings,
    repository: GenerationIngestionRepository,
    storage: PrivateStorageWriter,
    output: GeneratedOutput,
) -> IngestedAsset:
    """Persist one validated output into the fixed private media bucket.

    This function does not fetch provider URLs, call providers, or expose an
    endpoint. The worker must pass a trusted job/lease handoff and a bounded,
    seekable quarantine file.
    """
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise IngestionRejected("media_storage_not_configured")

    try:
        binding = repository.get_current_binding(
            output.job_id, output.attempt, output.lease_token
        )
    except WorkerLeaseLost:
        # A prior commit may have succeeded while its HTTP response was lost.
        # Reconcile only the canonical result attached to this exact job attempt.
        reconcile = getattr(repository, "get_committed_asset", None)
        if callable(reconcile):
            try:
                existing = reconcile(output.job_id, output.attempt, output.lease_token)
            except Exception as exc:
                logger.warning("Generated media receipt reconciliation failed: error_type=%s", type(exc).__name__)
                raise IngestionRejected("generation_media_receipt_unavailable") from exc
            if existing is not None:
                return existing
        raise
    except Exception as exc:
        logger.warning("Generation ingestion binding lookup failed: error_type=%s", type(exc).__name__)
        raise IngestionRejected("worker_lease_unavailable") from exc

    if (
        binding.job_id != output.job_id
        or binding.attempt != output.attempt
        or binding.lease_token != output.lease_token
    ):
        raise WorkerLeaseLost("worker_lease_lost")

    size, digest, extension = _sha256_and_validate(
        output.file_obj, output.declared_content_type
    )
    file_type = output.declared_content_type
    file_name = _generated_name(binding.job_id, extension)
    object_path = f"{binding.owner_id}/generated/{uuid4()}.{extension}"

    try:
        storage.upload(
            bucket=BUCKET,
            object_path=object_path,
            content_type=file_type,
            size_bytes=size,
            chunks=_chunks(output.file_obj),
        )
    except Exception as exc:
        logger.warning("Generated media Storage upload failed: error_type=%s", type(exc).__name__)
        raise IngestionRejected("storage_upload_failed") from exc

    try:
        asset, created = repository.commit_asset_if_lease_current(
            binding,
            object_path=object_path,
            file_name=file_name,
            file_type=file_type,
            size_bytes=size,
            sha256=digest,
        )
    except WorkerLeaseLost:
        # A 55000 response can mean either that this lease is stale or that a
        # previous request already committed and cleared the lease. Never
        # delete the uploaded object until the canonical receipt is checked.
        reconcile = getattr(repository, "get_committed_asset", None)
        if callable(reconcile):
            try:
                existing = reconcile(output.job_id, output.attempt, output.lease_token)
            except Exception as exc:
                logger.error(
                    "Generated media lease rejection could not be reconciled; object retained: error_type=%s",
                    type(exc).__name__,
                )
                raise IngestionRejected("generation_media_receipt_unavailable") from exc
            if existing is not None:
                return existing
        _compensate_or_enqueue(repository, storage, binding.owner_id, object_path, "worker_lease_lost")
        raise
    except CommitRejected as exc:
        _compensate_or_enqueue(repository, storage, binding.owner_id, object_path, "media_record_failed")
        logger.warning("Generated media metadata commit was rejected: error_type=%s", type(exc).__name__)
        raise IngestionRejected("media_record_failed") from exc
    except Exception as exc:
        # Network/5xx/malformed-success outcomes may have committed. Reconcile
        # if possible, but retain the object if the outcome cannot be proven.
        reconcile = getattr(repository, "get_committed_asset", None)
        if callable(reconcile):
            try:
                existing = reconcile(output.job_id, output.attempt, output.lease_token)
            except Exception as reconcile_exc:
                logger.error(
                    "Generated media commit outcome is unknown; object retained for safe reconciliation: error_type=%s",
                    type(reconcile_exc).__name__,
                )
                raise IngestionRejected("media_commit_outcome_unknown") from exc
            if existing is not None:
                return existing
        logger.error(
            "Generated media commit outcome could not be proven; object retained: error_type=%s",
            type(exc).__name__,
        )
        raise IngestionRejected("media_commit_outcome_unknown") from exc

    if asset.owner_id != binding.owner_id or asset.project_id != binding.project_id:
        # Never return a receipt that crosses the trusted job ownership boundary.
        _compensate_or_enqueue(repository, storage, binding.owner_id, object_path, "asset_binding_mismatch")
        raise IngestionRejected("asset_binding_mismatch")

    if not created:
        # A previous attempt already committed this job's asset. Remove this
        # redundant object and return the canonical existing asset receipt.
        _compensate_or_enqueue(repository, storage, binding.owner_id, object_path, "duplicate_job_output")
        return asset
    return asset


def _compensate_or_enqueue(
    repository: GenerationIngestionRepository,
    storage: PrivateStorageWriter,
    owner_id: UUID,
    object_path: str,
    reason: str,
) -> None:
    try:
        storage.delete(bucket=BUCKET, object_path=object_path)
        return
    except Exception as exc:
        logger.warning("Generated media compensation failed: error_type=%s", type(exc).__name__)
    try:
        repository.record_orphan_cleanup(
            owner_id=owner_id, object_path=object_path, reason=reason
        )
    except Exception as exc:
        # The worker must emit an operator-visible alert; do not log the path.
        logger.error("Generated media orphan cleanup could not be recorded: error_type=%s", type(exc).__name__)
