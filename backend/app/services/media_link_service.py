import logging
import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_library_service import _valid_uuid, _ensure_owned_project

logger = logging.getLogger(__name__)

WORKSPACES = {
    "mini_cinema", "image_studio", "video_studio", "audio_studio", "music_studio",
    "editor", "advertising", "coaching", "education", "social_video", "afisha",
    "script_scenes", "prompt_studio", "character_studio", "other",
}
RELATIONS = {"input", "reference", "output", "attachment", "cover", "soundtrack"}
SAFE_LINK_METADATA = {"label", "note"}
LINK_FIELDS = "id,asset_id,project_id,workspace_key,relation_type,display_order,metadata,created_at"
LINK_LIST_FIELDS = LINK_FIELDS + ",media_assets!inner(archived_at)"


def _request(settings: Settings, method: str, *, params=None, json=None, prefer=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Accept": "application/json",
    }
    if json is not None:
        headers["Content-Type"] = "application/json"
    if prefer:
        headers["Prefer"] = prefer
    try:
        response = httpx.request(
            method,
            f"{settings.supabase_url.rstrip('/')}/rest/v1/media_asset_links",
            headers=headers,
            params=params,
            json=json,
            timeout=12.0,
        )
        response.raise_for_status()
        return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        logger.warning("Media link request failed: status_code=%s", exc.response.status_code)
        if exc.response.status_code in {404, 409, 422}:
            raise HTTPException(status_code=409, detail="The media link could not be created or changed.") from exc
        raise HTTPException(status_code=502, detail="The media library rejected the link request.") from exc
    except httpx.HTTPError as exc:
        logger.warning("Media link request failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The media library is temporarily unavailable.") from exc


def _find_equivalent_link(settings: Settings, owner_id: str, payload: dict) -> list[dict]:
    params = {
        "select": LINK_FIELDS,
        "owner_id": f"eq.{owner_id}",
        "asset_id": f"eq.{payload['asset_id']}",
        "workspace_key": f"eq.{payload['workspace_key']}",
        "relation_type": f"eq.{payload['relation_type']}",
        "limit": "1",
    }
    params["project_id"] = f"eq.{payload['project_id']}" if payload.get("project_id") else "is.null"
    return _request(settings, "GET", params=params)


def create_media_asset_link(
    settings: Settings,
    owner_id: str,
    *,
    asset_id: str,
    workspace_key: str,
    relation_type: str,
    project_id: str | None = None,
    display_order: int = 0,
    metadata: dict | None = None,
) -> dict:
    uid = _valid_uuid(owner_id, "account ID")
    asset = _valid_uuid(asset_id, "media asset ID")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Media storage is not configured.")
    if workspace_key not in WORKSPACES:
        raise HTTPException(status_code=422, detail="Unsupported media workspace.")
    if relation_type not in RELATIONS:
        raise HTTPException(status_code=422, detail="Unsupported media relation type.")
    if not isinstance(display_order, int) or isinstance(display_order, bool) or not 0 <= display_order <= 100000:
        raise HTTPException(status_code=422, detail="Display order must be between 0 and 100000.")
    if project_id is not None:
        project = _valid_uuid(project_id, "project ID")
        _ensure_owned_project(settings, uid, project)
    asset_rows = _asset_owner_lookup(settings, uid, asset)
    if not asset_rows:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    payload = {
        "owner_id": uid,
        "asset_id": asset,
        "project_id": project if project_id is not None else None,
        "workspace_key": workspace_key,
        "relation_type": relation_type,
        "display_order": display_order,
        "metadata": {key: value[:300] for key, value in (metadata or {}).items() if key in SAFE_LINK_METADATA and isinstance(value, str)} if isinstance(metadata, dict) else {},
    }
    existing = _find_equivalent_link(settings, uid, payload)
    if existing:
        return _public_link(existing[0])
    try:
        rows = _request(settings, "POST", params={"select": LINK_FIELDS}, json=payload, prefer="return=representation")
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        existing = _find_equivalent_link(settings, uid, payload)
        if existing:
            return _public_link(existing[0])
        raise
    if not rows:
        existing = _find_equivalent_link(settings, uid, payload)
        if existing:
            return _public_link(existing[0])
        raise HTTPException(status_code=502, detail="The media link was not confirmed by the database.")
    return _public_link(rows[0])


def _asset_owner_lookup(settings: Settings, owner_id: str, asset_id: str) -> list[dict]:
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Accept": "application/json",
    }
    try:
        response = httpx.get(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/media_assets",
            headers=headers,
            params={"select": "id", "id": f"eq.{asset_id}", "owner_id": f"eq.{owner_id}", "archived_at": "is.null", "limit": "1"},
            timeout=12.0,
        )
        response.raise_for_status()
        return response.json()
    except httpx.HTTPStatusError as exc:
        logger.warning("Media asset link owner check failed: status_code=%s", exc.response.status_code)
        raise HTTPException(status_code=502, detail="The media library could not verify the asset.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Media asset link owner check failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=503, detail="The media library is temporarily unavailable.") from exc


def _public_link(row: dict) -> dict:
    return {
        "id": row["id"],
        "asset_id": row["asset_id"],
        "project_id": row.get("project_id"),
        "workspace_key": row["workspace_key"],
        "relation_type": row["relation_type"],
        "display_order": row.get("display_order", 0),
        "metadata": {key: value for key, value in (row.get("metadata") or {}).items() if key in SAFE_LINK_METADATA and isinstance(value, str)} if isinstance(row.get("metadata"), dict) else {},
        "created_at": row["created_at"],
    }


def list_media_asset_links(
    settings: Settings,
    owner_id: str,
    *,
    workspace_key: str | None = None,
    project_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    include_archived: bool = False,
) -> list[dict]:
    uid = _valid_uuid(owner_id, "account ID")
    if workspace_key is not None and workspace_key not in WORKSPACES:
        raise HTTPException(status_code=422, detail="Unsupported media workspace.")
    params = {
        "select": LINK_LIST_FIELDS,
        "owner_id": f"eq.{uid}",
        "order": "display_order.asc,created_at.desc,id.desc",
        "limit": str(max(1, min(limit, 100))),
        "offset": str(max(0, offset)),
    }
    if not include_archived:
        params["media_assets.archived_at"] = "is.null"
    if workspace_key:
        params["workspace_key"] = f"eq.{workspace_key}"
    if project_id is not None:
        project = _valid_uuid(project_id, "project ID")
        _ensure_owned_project(settings, uid, project)
        params["project_id"] = f"eq.{project}"
    rows = _request(settings, "GET", params=params)
    return [_public_link(row) for row in rows]


def delete_media_asset_link(settings: Settings, owner_id: str, link_id: str) -> dict:
    uid = _valid_uuid(owner_id, "account ID")
    link = _valid_uuid(link_id, "media link ID")
    rows = _request(
        settings, "DELETE",
        params={"id": f"eq.{link}", "owner_id": f"eq.{uid}", "select": "id"},
        prefer="return=representation",
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Media link not found.")
    # Unlinking never deletes the underlying media asset or Storage object.
    return {"id": rows[0]["id"], "unlinked": True}
