"""Fail-closed access to the server-owned media storage quota ledger."""
import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


def _rpc(settings: Settings, name: str, payload: dict):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Storage quota protection is not configured.")
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/{name}"
    try:
        response = httpx.post(
            url,
            json=payload,
            headers=service_role_headers(settings.supabase_service_role_key, prefer=None),
            timeout=8.0,
        )
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail="Storage quota protection is temporarily unavailable.",
        ) from exc


def reserve_storage_quota(
    settings: Settings, *, user_id: str, bucket_id: str, object_path: str,
    reserved_bytes: int, user_quota_bytes: int,
) -> dict:
    result = _rpc(settings, "reserve_storage_quota", {
        "p_user_id": user_id,
        "p_bucket_id": bucket_id,
        "p_object_path": object_path,
        "p_reserved_bytes": reserved_bytes,
        "p_user_quota_bytes": user_quota_bytes,
    })
    if not isinstance(result, dict) or result.get("allowed") is not True:
        if isinstance(result, dict) and result.get("allowed") is False:
            raise HTTPException(status_code=413, detail="Недостаточно места в хранилище аккаунта.")
        raise HTTPException(status_code=503, detail="Storage quota reservation could not be confirmed.")
    return result


def finalize_storage_quota(settings: Settings, *, reservation_id: str, actual_bytes: int) -> dict:
    result = _rpc(settings, "finalize_storage_quota", {
        "p_reservation_id": reservation_id,
        "p_actual_bytes": actual_bytes,
    })
    if not isinstance(result, dict) or result.get("accepted") is not True:
        return {"accepted": False, "cleanup_required": True}
    return result


def release_storage_quota(settings: Settings, *, reservation_id: str) -> bool:
    return _rpc(settings, "release_storage_quota", {
        "p_reservation_id": reservation_id,
    }) is True


def mark_storage_object_deleted(settings: Settings, *, bucket_id: str, object_path: str) -> bool:
    return _rpc(settings, "mark_storage_object_deleted", {
        "p_bucket_id": bucket_id,
        "p_object_path": object_path,
    }) is True
