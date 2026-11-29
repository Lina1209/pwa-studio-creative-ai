"""Server-only database boundary for character-reference upload reservations."""
import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_access import canonical_uuid


def _rpc(settings: Settings, function_name: str, payload: dict):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media metadata storage is not configured.")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    # sb_secret keys are apikey-only; legacy service-role JWTs also use Bearer.
    if settings.supabase_service_role_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {settings.supabase_service_role_key}"
    try:
        response = httpx.post(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/{function_name}",
            headers=headers, json=payload, timeout=15.0,
        )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code in (404, 409, 422):
            raise HTTPException(status_code=409, detail="Media upload reservation could not be created.") from exc
        raise HTTPException(status_code=502, detail="Media metadata storage rejected the operation.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Media metadata storage is temporarily unavailable.") from exc


def get_owned_character_for_media_upload(
    settings: Settings, character_id: str, authenticated_owner_id: str
) -> dict:
    character = canonical_uuid(character_id, "character")
    owner = canonical_uuid(authenticated_owner_id, "owner")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media metadata storage is not configured.")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Accept": "application/json",
    }
    # sb_secret keys are apikey-only; legacy service-role JWTs also use Bearer.
    if settings.supabase_service_role_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {settings.supabase_service_role_key}"
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/characters",
            headers=headers,
            params={"select": "id,owner_id", "id": f"eq.{character}",
                    "owner_id": f"eq.{owner}", "limit": "1"},
            timeout=12.0,
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise HTTPException(status_code=404, detail="Character not found.")
        row = rows[0]
        # Defense in depth: never trust a PostgREST response that does not
        # exactly match both identifiers used in the owner-scoped query.
        if (not isinstance(row, dict) or row.get("id") != character
                or row.get("owner_id") != owner):
            raise HTTPException(status_code=404, detail="Character not found.")
        return row
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=502, detail="Character ownership lookup failed.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Character metadata is temporarily unavailable.") from exc


def reserve_character_reference_upload(settings: Settings, plan) -> dict:
    result = _rpc(settings, "pwa_reserve_character_reference_upload_v2", {
        "p_owner_id": plan.owner_id,
        "p_character_id": plan.character_id,
        "p_local_reference_id": plan.local_reference_id,
        "p_asset_id": plan.asset_id,
        "p_operation_id": plan.outbox_event.id,
        "p_event_id": plan.outbox_event.id,
        "p_idempotency_key": plan.outbox_event.idempotency_key,
        "p_file_name": plan.file_name,
        "p_file_type": plan.file_type,
        "p_bucket": plan.bucket,
        "p_storage_path": plan.storage_path,
        "p_size_bytes": plan.size_bytes,
        "p_content_sha256": plan.content_sha256,
        "p_width": plan.width,
        "p_height": plan.height,
    })
    if isinstance(result, list):
        result = result[0] if result else None
    if (not isinstance(result, dict)
            or result.get("id") != plan.asset_id
            or result.get("owner_id") != plan.owner_id
            or result.get("character_id") != plan.character_id
            or result.get("local_reference_id") != plan.local_reference_id):
        raise HTTPException(status_code=502, detail="Media upload reservation returned an invalid identity mapping.")
    return result


def mark_character_reference_object_uploaded(settings: Settings, plan) -> dict:
    result = _rpc(settings, "pwa_mark_character_reference_object_uploaded", {
        "p_owner_id": plan.owner_id,
        "p_asset_id": plan.asset_id,
        "p_operation_id": plan.outbox_event.id,
    })
    if isinstance(result, list):
        result = result[0] if result else None
    if not isinstance(result, dict) or result.get("id") != plan.asset_id:
        raise HTTPException(status_code=502, detail="Media upload status returned an invalid result.")
    return result


def attach_character_reference(
    settings: Settings,
    authenticated_owner_id: str,
    character_id: str,
    request: dict,
) -> dict:
    """Commit one verified staged image to a passport slot through the atomic RPC."""
    owner = canonical_uuid(authenticated_owner_id, "owner")
    character = canonical_uuid(character_id, "character")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media metadata storage is not configured.")

    payload = {
        "p_owner_id": owner,
        "p_character_id": character,
        "p_expected_character_version": request["expected_character_version"],
        "p_slot_id": request["slot_id"],
        "p_asset_local_reference_id": request["asset_local_reference_id"],
        "p_operation_id": str(request["operation_id"]),
        "p_expected_sha256": request["expected_sha256"],
        "p_expected_size_bytes": request["expected_size_bytes"],
        "p_expected_file_type": request["expected_file_type"],
        "p_display_name": request["display_name"].strip(),
    }
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    if settings.supabase_service_role_key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {settings.supabase_service_role_key}"

    try:
        response = httpx.post(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/pwa_attach_character_reference_v1",
            headers=headers,
            json=payload,
            timeout=15.0,
        )
        response.raise_for_status()
        result = response.json()
    except httpx.HTTPStatusError as exc:
        try:
            body = exc.response.json()
        except ValueError:
            body = {}
        code = body.get("code") if isinstance(body, dict) else None
        if code == "P0002":
            raise HTTPException(status_code=404, detail="Character or staged image not found.") from exc
        if code == "22023":
            raise HTTPException(status_code=422, detail="Character reference attachment request is invalid.") from exc
        if code in {"23505", "23514", "40001"} or exc.response.status_code == 409:
            raise HTTPException(status_code=409, detail="Character reference attachment conflicts with the current passport state.") from exc
        raise HTTPException(status_code=502, detail="Media metadata storage rejected the attachment.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Media metadata storage is temporarily unavailable.") from exc

    if isinstance(result, list):
        result = result[0] if result else None
    if not isinstance(result, dict):
        raise HTTPException(status_code=502, detail="Media attachment returned an invalid response.")
    if result.get("not_found") is True:
        raise HTTPException(status_code=404, detail="Character not found.")
    if result.get("conflict") is True:
        raise HTTPException(status_code=409, detail="Character passport was changed on another device.")

    try:
        asset_id = canonical_uuid(result.get("asset_id"), "media asset")
        receipt_id = canonical_uuid(result.get("receipt_id"), "attachment receipt")
    except HTTPException as exc:
        raise HTTPException(status_code=502, detail="Media attachment returned an invalid identity.") from exc

    version = result.get("character_version")
    if (
        result.get("character_id") != character
        or result.get("slot_id") != payload["p_slot_id"]
        or result.get("asset_local_reference_id") != payload["p_asset_local_reference_id"]
        or result.get("operation_id") != payload["p_operation_id"]
        or result.get("attachment_status") != "attached"
        or isinstance(version, bool)
        or not isinstance(version, int)
        or version != payload["p_expected_character_version"] + 1
    ):
        raise HTTPException(status_code=502, detail="Media attachment identity did not match the request.")

    return {
        "character_id": character,
        "character_version": version,
        "slot_id": payload["p_slot_id"],
        "asset_local_reference_id": payload["p_asset_local_reference_id"],
        "asset_id": asset_id,
        "attachment_status": "attached",
        "operation_id": payload["p_operation_id"],
        "receipt_id": receipt_id,
    }
