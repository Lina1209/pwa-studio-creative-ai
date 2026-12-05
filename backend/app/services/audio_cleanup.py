"""Best-effort audio artifact cleanup with durable job-level recovery markers."""
from __future__ import annotations

from datetime import datetime, timezone


def cleanup_audio_artifacts(
    settings,
    *,
    owner_id: str,
    job: dict,
    job_id: str,
    job_kind: str,
    object_path: str,
    asset_id: str | None,
    metadata_attempted: bool,
    uploaded: bool,
    rest_call,
    storage_client_factory,
    headers_factory,
) -> dict:
    """Delete partial artifacts and persist a retry marker if any cleanup fails."""
    metadata_pending = False
    object_pending = False
    cleanup_errors: list[str] = []

    if metadata_attempted:
        try:
            rest_call(
                settings, "DELETE", "media_assets",
                params={"generation_job_id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
            )
        except Exception as exc:
            metadata_pending = True
            cleanup_errors.append(f"metadata:{type(exc).__name__}")

    if uploaded:
        try:
            delete_url = (
                f"{settings.supabase_url.rstrip('/')}/storage/v1/object/"
                f"studio-media/{object_path}"
            )
            with storage_client_factory(timeout=15.0) as client:
                response = client.delete(delete_url, headers=headers_factory(settings))
                # 404 means the object is already absent; other non-2xx results
                # must not be mistaken for successful cleanup.
                if response.status_code != 404:
                    response.raise_for_status()
        except Exception as exc:
            object_pending = True
            cleanup_errors.append(f"object:{type(exc).__name__}")

    pending = metadata_pending or object_pending
    job_settings = job.get("settings") if isinstance(job, dict) else {}
    if not isinstance(job_settings, dict):
        job_settings = {}
    patch = {
        "status": "failed",
        "error_code": f"{job_kind}_cleanup_pending" if pending else f"{job_kind}_generation_failed",
        "error_message": (
            "Не удалось полностью очистить временные аудиофайлы; требуется повторная проверка."
            if pending else
            "Не удалось создать или сохранить аудиофайл."
        ),
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    if pending:
        patch["settings"] = {
            **job_settings,
            "storage_cleanup": {
                "required": True,
                "bucket_id": "studio-media",
                "object_path": object_path if object_pending else None,
                "media_asset_id": asset_id if metadata_pending else None,
                "metadata_cleanup_pending": metadata_pending,
                "object_cleanup_pending": object_pending,
                "last_error": cleanup_errors,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            },
        }
    try:
        rest_call(
            settings, "PATCH", "generation_jobs",
            params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
            json_body=patch,
        )
    except Exception:
        # The original request error remains primary. A future reconciler must
        # also inspect stale processing/failed jobs where this write did not stick.
        pass
    return {"metadata_cleanup_pending": metadata_pending, "object_cleanup_pending": object_pending}
