"""Leased, bounded retry worker for failed audio artifact cleanup markers.

The callable worker is intentionally not wired to a public route or scheduler.
Operational rollout is a separate, explicitly reviewed step.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import uuid4

MAX_CLEANUP_ATTEMPTS = 8
BASE_RETRY_SECONDS = 30
MAX_RETRY_SECONDS = 3600
LEASE_TTL_SECONDS = 120
STALE_PENDING_ALERT_SECONDS = 3600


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


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _retry_delay_seconds(attempt_count: int) -> int:
    exponent = max(0, min(int(attempt_count) - 1, 20))
    return min(BASE_RETRY_SECONDS * (2 ** exponent), MAX_RETRY_SECONDS)


def reconcile_audio_cleanup_markers(
    settings,
    *,
    rest_call,
    storage_client_factory,
    headers_factory,
    batch_size: int = 25,
    now: datetime | None = None,
) -> dict:
    """Retry due cleanup markers for at most batch_size jobs."""
    if not 1 <= batch_size <= 100:
        raise ValueError("batch_size must be between 1 and 100")

    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    now_iso = current.isoformat()
    # Sample the oldest unresolved markers separately from the due-work
    # batch, so monitoring still sees jobs currently waiting in backoff.
    metric_jobs = rest_call(
        settings,
        "GET",
        "generation_jobs",
        params={
            "select": "settings,created_at,updated_at",
            "settings->storage_cleanup->>required": "eq.true",
            "limit": "100",
            "order": "created_at.asc",
        },
    )
    if not isinstance(metric_jobs, list):
        raise ValueError("generation_jobs cleanup metrics query returned an invalid payload")

    common_filters = {
        "settings->storage_cleanup->>required": "eq.true",
        "limit": str(batch_size),
        "order": "updated_at.asc",
    }
    # JSON text extraction (->>) returns text, so exhausted uses text operators.
    # Split both retry eligibility and the legacy-null exhausted state into
    # simple PostgREST filters rather than relying on a compound OR expression.
    retry_filters = [
        {"settings->storage_cleanup->>next_retry_at": f"lte.{now_iso}"},
        {"settings->storage_cleanup->>next_retry_at": "is.null"},
    ]
    exhausted_filters = [
        {"settings->storage_cleanup->>exhausted": "neq.true"},
        {"settings->storage_cleanup->>exhausted": "is.null"},
    ]
    jobs_by_id = {}
    for retry_filter in retry_filters:
        for exhausted_filter in exhausted_filters:
            candidates = rest_call(
                settings,
                "GET",
                "generation_jobs",
                params={
                    **common_filters,
                    **retry_filter,
                    **exhausted_filter,
                    "select": "id,owner_id,kind,settings,created_at,updated_at",
                },
            )
            if not isinstance(candidates, list):
                raise ValueError("generation_jobs cleanup query returned an invalid payload")
            for candidate in candidates:
                if isinstance(candidate, dict) and candidate.get("id") is not None:
                    jobs_by_id.setdefault(candidate["id"], candidate)
    jobs = list(jobs_by_id.values())[:batch_size]
    if not isinstance(jobs, list):
        raise ValueError("generation_jobs cleanup query returned an invalid payload")

    stats = {
        "scanned": len(jobs),
        "completed": 0,
        "pending": 0,
        "skipped": 0,
        "retry_deferred": 0,
        "exhausted": 0,
        "lease_conflict": 0,
        "lease_release_failed": 0,
        "lease_finalize_rejected": 0,
        "metadata_failures": 0,
        "object_failures": 0,
        "oldest_pending_age_seconds": 0,
        "alert_codes": [],
    }
    alert_codes: set[str] = set()
    stats["pending_sampled"] = 0
    stats["exhausted_sampled"] = 0
    for metric_job in metric_jobs:
        metric_settings = metric_job.get("settings") if isinstance(metric_job, dict) else None
        metric_marker = metric_settings.get("storage_cleanup") if isinstance(metric_settings, dict) else None
        if not isinstance(metric_marker, dict) or metric_marker.get("required") is not True:
            continue
        stats["pending_sampled"] += 1
        if metric_marker.get("exhausted") is True:
            stats["exhausted_sampled"] += 1
        first_failed = (
            metric_marker.get("first_failed_at")
            or metric_marker.get("last_attempt_at")
            or metric_job.get("updated_at")
            or metric_job.get("created_at")
        )
        first_dt = _parse_datetime(first_failed)
        if first_dt:
            age = max(0, int((current - first_dt).total_seconds()))
            stats["oldest_pending_age_seconds"] = max(
                stats["oldest_pending_age_seconds"], age
            )
    if stats["oldest_pending_age_seconds"] >= STALE_PENDING_ALERT_SECONDS:
        alert_codes.add("AUDIO_CLEANUP_PENDING_OVER_1H")
    if stats["exhausted_sampled"]:
        alert_codes.add("AUDIO_CLEANUP_RETRIES_EXHAUSTED")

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
            or marker.get("exhausted") is True
            or marker.get("bucket_id") != "studio-media"
        ):
            stats["skipped"] += 1
            continue

        next_retry_at = _parse_datetime(marker.get("next_retry_at"))
        if next_retry_at and next_retry_at > current:
            stats["retry_deferred"] += 1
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
                "p_ttl_seconds": LEASE_TTL_SECONDS,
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
                    stats["metadata_failures"] += 1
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
                        stats["metadata_failures"] += 1

            if object_pending:
                object_path = marker.get("object_path")
                if not _valid_object_path(owner_id, kind, object_path):
                    errors.append("object:invalid_path")
                    stats["object_failures"] += 1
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
                        stats["object_failures"] += 1

            attempt_count = int(marker.get("attempt_count") or 0) + 1
            first_failed_at = (
                marker.get("first_failed_at")
                or marker.get("last_attempt_at")
                or job.get("updated_at")
                or job.get("created_at")
                or now_iso
            )
            updated_marker = {
                **marker,
                "required": metadata_pending or object_pending,
                "metadata_cleanup_pending": metadata_pending,
                "object_cleanup_pending": object_pending,
                "last_attempt_at": now_iso,
                "attempt_count": attempt_count,
                "first_failed_at": first_failed_at,
                # Exception class names and fixed reason codes only: no URLs,
                # object paths, credentials, response bodies, or user data.
                "last_error": errors,
            }

            if not updated_marker["required"]:
                updated_marker.update({
                    "completed_at": now_iso,
                    "next_retry_at": None,
                    "exhausted": False,
                })
            elif errors and attempt_count >= MAX_CLEANUP_ATTEMPTS:
                updated_marker.update({
                    "exhausted": True,
                    "next_retry_at": None,
                })
                stats["exhausted"] += 1
                alert_codes.add("AUDIO_CLEANUP_RETRIES_EXHAUSTED")
            else:
                retry_at = current + timedelta(seconds=_retry_delay_seconds(attempt_count))
                updated_marker.update({
                    "exhausted": False,
                    "next_retry_at": retry_at.isoformat(),
                })
                stats["pending"] += 1

            # Finalize through one database transaction that locks and
            # validates the live lease token before changing the cleanup marker.
            # This fences stale workers even if their lease expired mid-flight.
            finalized = _rpc_value(
                rest_call(
                    settings,
                    "POST",
                    "rpc/finalize_generation_worker_cleanup",
                    json_body={
                        "p_job_id": job_id,
                        "p_owner_id": owner_id,
                        "p_lease_token": lease_token,
                        "p_cleanup_marker": updated_marker,
                        "p_updated_at": now_iso,
                    },
                ),
                "finalize_generation_worker_cleanup",
            )
            if finalized is not True:
                stats["lease_finalize_rejected"] += 1
                raise RuntimeError("audio cleanup marker finalization rejected by lease")

            if not updated_marker["required"]:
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

    stats["alert_codes"] = sorted(alert_codes)
    return stats
