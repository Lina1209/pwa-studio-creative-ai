"""Recovery worker for stale private-media upload operations.

Run periodically from a trusted server-side scheduler. It never deletes Storage
objects: it either restores the missing metadata row or marks a confirmed-missing
object as failed. Leases prevent concurrent workers from processing one row.
"""
import logging
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx

from app.core.config import Settings
from app.services.media_upload_service import (
    BUCKET, _MEDIA_SELECT, _headers, _rpc, _set_upload_state,
)

logger = logging.getLogger(__name__)


def reconcile_stale_media_uploads(settings: Settings, *, older_than_seconds: int = 600,
                                  limit: int = 25, lease_seconds: int = 300) -> dict:
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise RuntimeError("Media upload recovery is not configured.")
    cutoff = (datetime.now(timezone.utc) - timedelta(seconds=max(older_than_seconds, 60))).isoformat()
    operations = _rpc(settings, "claim_stale_media_uploads", {
        "p_before": cutoff,
        "p_lease_seconds": lease_seconds,
        "p_limit": limit,
    })
    summary = {"claimed": len(operations), "completed": 0, "failed": 0, "deferred": 0}
    base = settings.supabase_url.rstrip("/")

    for operation in operations:
        owner_id = operation["owner_id"]
        key = operation["idempotency_key"]
        lease_token = operation["lease_token"]
        object_path = operation["object_path"]
        try:
            with httpx.Client(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
                metadata_response = client.get(
                    f"{base}/rest/v1/media_assets",
                    params={
                        "select": _MEDIA_SELECT,
                        "owner_id": f"eq.{owner_id}",
                        "storage_path": f"eq.{object_path}",
                        "limit": "1",
                    },
                    headers=_headers(settings),
                )
                metadata_response.raise_for_status()
                rows = metadata_response.json()
                if isinstance(rows, list) and rows:
                    asset_id = rows[0].get("id")
                    if asset_id and _set_upload_state(
                        settings, owner_id, key, "completed",
                        media_asset_id=str(asset_id), lease_token=lease_token,
                    ):
                        summary["completed"] += 1
                    else:
                        summary["deferred"] += 1
                    continue

                storage_url = f"{base}/storage/v1/object/{BUCKET}/{quote(object_path, safe='/')}"
                head = client.head(storage_url, headers=_headers(settings))
                if head.status_code == 404:
                    if _set_upload_state(
                        settings, owner_id, key, "failed",
                        error_code="storage_object_not_found", lease_token=lease_token,
                    ):
                        summary["failed"] += 1
                    else:
                        summary["deferred"] += 1
                    continue
                head.raise_for_status()

                insert = client.post(
                    f"{base}/rest/v1/media_assets",
                    params={"select": _MEDIA_SELECT, "on_conflict": "owner_id,storage_path"},
                    json={
                        "owner_id": owner_id,
                        "project_id": operation.get("project_id"),
                        "file_name": operation["file_name"],
                        "file_type": operation["file_type"],
                        "storage_path": object_path,
                        "metadata": {
                            "size_bytes": operation["size_bytes"],
                            "category": operation["category"],
                            "moderation_status": "pending",
                            "recovered_upload": True,
                        },
                    },
                    headers={**_headers(settings, "application/json"), "Prefer": "resolution=ignore-duplicates,return=representation"},
                )
                insert.raise_for_status()
                inserted = insert.json()
                if not isinstance(inserted, list) or not inserted:
                    existing = client.get(
                        f"{base}/rest/v1/media_assets",
                        params={"select": "id", "owner_id": f"eq.{owner_id}",
                                "storage_path": f"eq.{object_path}", "limit": "1"},
                        headers=_headers(settings),
                    )
                    existing.raise_for_status()
                    inserted = existing.json()
                if not isinstance(inserted, list) or not inserted or not inserted[0].get("id"):
                    summary["deferred"] += 1
                    continue
                if _set_upload_state(
                    settings, owner_id, key, "completed",
                    media_asset_id=str(inserted[0]["id"]), lease_token=lease_token,
                ):
                    summary["completed"] += 1
                else:
                    summary["deferred"] += 1
        except Exception as exc:
            logger.warning("Media upload recovery deferred: error_type=%s", type(exc).__name__)
            summary["deferred"] += 1
    return summary
