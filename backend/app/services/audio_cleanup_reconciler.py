"""Idempotent, bounded retry worker for failed audio artifact cleanup markers.

This callable worker uses a fenced per-job lease. It is deliberately not wired
to a public route or scheduler; operational rollout remains a separate decision.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4


def _valid_object_path(owner_id: str, kind: str, object_path: object) -> bool:
    if not isinstance(object_path, str) or not object_path:
        return False
    prefix = f"{owner_id}/{kind}/"
    parts = object_path.split("/")
    return (
        object_path.startswith(prefix)
        and not object_path.startswith("/")
        and all(part not in {"", ".", ".."} for part in parts)
        and len(parts) == 3
    )


def _rpc_value(value, function_name: str):
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        value = value.get(function_name)
    return value


def reconcile_audio_cleanup_markers(
    settings,
    *,
    rest_call,
    storage_client_factory,
    headers_factory,
    batch_size: int = 25,
) -> dict:
    """Retry pending audio metadata/object deletions for at most batch_size jobs."""
    if not 1 <= batch_size <= 100:
        raise ValueError("batch_size must be between 1 and 100")

    jobs = rest_call(
        settings,
        "GET",
        "generation_jobs",
        params={
            "select": "id,owner_id,kind,settings",
            "settings->storage_cleanup->>required": "eq.true",
            "limit": str(batch_size),
            "order": "updated_at.asc",
        },
    )
    if not isinstance(jobs, list):
        raise ValueError("generation_jobs cleanup query returned an invalid payload")

    stats = {
        "scanned": len(jobs),
        "completed": 0,
        "pending": 0,
        "skipped": 0,
        "lease_conflict": 0,
        "lease_release_failed": 0,
    }
    for job in jobs:
        if not isinstance(job, dict):
            stats["skipped"] += 1
            continue
        owner_id, job_id, kind = job.get("owner_id"), job.get("id"), job.get("kind")
        settings_data = job.get("settings")
        marker = settings_data.get("storage_cleanup") if isinstance(settings_data, dict) else None
        if (
            not isinstance(owner_id, str)
            or not isinstance(job_id, str)
            or kind not in {"music", "speech"}
            or not isinstance(marker, dict)
            or marker.get("required") is not True
            or marker.get("bucket_id") != "studio-media"
        ):
            stats["skipped"] += 1
            continue

        # The database validates job ownership and atomically grants at most
        # one live token per job. No metadata or Storage mutation precedes it.
        lease_result = rest_call(
            settings,
            "POST",
            "rpc/acquire_generation_worker_lease",
            json_body={
                "p_job_id": job_id,
                "p_owner_id": owner_id,
                "p_worker_id": f"audio-cleanup-{uuid4()}",
                "p_ttl_seconds": 120,
            },
        )
        lease_token = _rpc_value(lease_result, "acquire_generation_worker_lease")
        if not lease_token:
            stats["lease_conflict"] += 1
            continue
        lease_token = str(lease_token)

        try:
            metadata_pending = marker.get("metadata_cleanup_pending") is True
            object_pending = marker.get("object_cleanup_pending") is True
            errors: list[str] = []

            if metadata_pending:
                asset_id = marker.get("media_asset_id")
                if not isinstance(asset_id, str) or not asset_id:
                    errors.append("metadata:missing_asset_id")
                else:
                    try:
                        rest_call(
                            settings,
                            "DELETE",
                            "media_assets",
                            params={"id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}"},
                        )
                        metadata_pending = False
                    except Exception as exc:
                        errors.append(f"metadata:{type(exc).__name__}")

            if object_pending:
                object_path = marker.get("object_path")
                if not _valid_object_path(owner_id, kind, object_path):
                    errors.append("object:invalid_path")
                else:
                    try:
                        delete_url = (
                            f"{settings.supabase_url.rstrip('/')}/storage/v1/object/"
                            f"studio-media/{object_path}"
                        )
                        with storage_client_factory(timeout=15.0) as client:
                            response = client.delete(delete_url, headers=headers_factory(settings))
                            if response.status_code != 404:
                                response.raise_for_status()
                        object_pending = False
                    except Exception as exc:
                        errors.append(f"object:{type(exc).__name__}")

            now = datetime.now(timezone.utc).isoformat()
            updated_marker = {
                **marker,
                "required": metadata_pending or object_pending,
                "metadata_cleanup_pending": metadata_pending,
                "object_cleanup_pending": object_pending,
                "last_attempt_at": now,
                "attempt_count": int(marker.get("attempt_count") or 0) + 1,
                "last_error": errors,
            }
            if not updated_marker["required"]:
                updated_marker["completed_at"] = now

            updated_settings = {**settings_data, "storage_cleanup": updated_marker}
            # Completion/pending statistics are recorded only after this durable
            # owner-scoped PATCH succeeds. If it fails, the exception propagates.
            rest_call(
                settings,
                "PATCH",
                "generation_jobs",
                params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                json_body={"settings": updated_settings, "updated_at": now},
            )
            if updated_marker["required"]:
                stats["pending"] += 1
            else:
                stats["completed"] += 1
        finally:
            # A stale worker cannot release a newer worker's lease: the RPC
            # requires this exact token. If release fails, TTL permits recovery.
            try:
                released = _rpc_value(
                    rest_call(
                        settings,
                        "POST",
                        "rpc/release_generation_worker_lease",
                        json_body={
                            "p_job_id": job_id,
                            "p_owner_id": owner_id,
                            "p_lease_token": lease_token,
                        },
                    ),
                    "release_generation_worker_lease",
                )
                if released is not True:
                    stats["lease_release_failed"] += 1
            except Exception:
                stats["lease_release_failed"] += 1

    return stats
