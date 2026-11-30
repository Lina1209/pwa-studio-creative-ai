"""Dependency-injected Storage adapter for the future private-media deletion worker.

This adapter performs one bounded delete operation only. It does not claim jobs,
read database rows, create URLs, retry, log, or mutate lifecycle state.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.services.media_deletion_policy import (
    PRIVATE_MEDIA_BUCKET,
    StorageDeleteDecision,
    StorageDeleteOutcome,
    classify_storage_delete_status,
    validate_media_object_path,
)


class StorageDeleteClient(Protocol):
    """Minimal trusted server-side Storage client interface."""

    def delete_object(self, bucket: str, object_path: str) -> int:
        """Delete one object and return the HTTP status code."""


@dataclass(frozen=True)
class StorageDeleteResult:
    decision: StorageDeleteDecision
    status_code: int | None


def delete_private_media_object(
    client: StorageDeleteClient,
    *,
    owner_id: str,
    object_path: str,
) -> StorageDeleteResult:
    """Validate trusted DB values, then delete from the one fixed private bucket.

    Invalid paths fail closed before the client is invoked. Transport failures
    are mapped to a safe retry decision without exposing exception text.
    """
    canonical_path = validate_media_object_path(owner_id, object_path)
    try:
        status_code = client.delete_object(PRIVATE_MEDIA_BUCKET, canonical_path)
    except (TimeoutError, ConnectionError, OSError):
        return StorageDeleteResult(
            StorageDeleteDecision(
                StorageDeleteOutcome.RETRY,
                "storage_transport_failure",
            ),
            None,
        )

    if not isinstance(status_code, int) or isinstance(status_code, bool):
        return StorageDeleteResult(
            StorageDeleteDecision(
                StorageDeleteOutcome.OPERATOR_ACTION,
                "invalid_storage_adapter_response",
            ),
            None,
        )
    return StorageDeleteResult(
        classify_storage_delete_status(status_code),
        status_code,
    )
