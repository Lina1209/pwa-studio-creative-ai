"""Private, bounded download and storage for completed Kling MP4 results.

Only Kling-owned HTTPS CDN hosts are accepted. Redirects are disabled to avoid
turning provider output URLs into an SSRF or credential-forwarding primitive.
Results are stored in the private studio-media bucket and are moderation-pending.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from urllib.parse import quote, urlsplit
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.authorship_policy import build_asset_provenance
from app.services.supabase_rest import service_role_headers
from app.services.media_upload_service import ensure_project_owned

MAX_RESULT_BYTES = 50 * 1024 * 1024
_ALLOWED_RESULT_HOST = "klingai.com"
_BUCKET = "studio-media"
_MEDIA_SELECT = "id,project_id,file_name,file_type,created_at,metadata"


def _validate_result_url(value: str) -> str:
    if not isinstance(value, str) or len(value) > 4096:
        raise HTTPException(status_code=422, detail="Ссылка на результат Kling некорректна.")
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Ссылка на результат Kling некорректна.") from exc
    if (
        parsed.scheme != "https" or not host
        or not (host == _ALLOWED_RESULT_HOST or host.endswith("." + _ALLOWED_RESULT_HOST))
        or parsed.username or parsed.password
        or port not in (None, 443) or parsed.fragment
    ):
        raise HTTPException(status_code=422, detail="Источник видео не входит в разрешённые домены Kling.")
    return value


def download_kling_mp4(video_url: str, *, client: httpx.Client | None = None):
    """Download a provider result into a bounded spooled file; never follow redirects."""
    url = _validate_result_url(video_url)
    spool = tempfile.SpooledTemporaryFile(max_size=4 * 1024 * 1024, mode="w+b")
    own_client = client is None
    active = client or httpx.Client(
        timeout=httpx.Timeout(90.0, connect=8.0),
        follow_redirects=False,
        trust_env=False,
    )
    response = None
    size = 0
    try:
        with active.stream("GET", url, headers={"Accept": "video/mp4,application/octet-stream"}) as response:
            if response.status_code in (301, 302, 303, 307, 308):
                raise HTTPException(status_code=502, detail="Kling вернул перенаправление; загрузка остановлена.")
            response.raise_for_status()
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type not in {"video/mp4", "application/octet-stream"}:
                raise HTTPException(status_code=415, detail="Kling вернул файл не в формате MP4.")
            declared = response.headers.get("content-length")
            if declared:
                try:
                    if int(declared) > MAX_RESULT_BYTES:
                        raise HTTPException(status_code=413, detail="Видео превышает лимит медиатеки 50 МБ.")
                except ValueError as exc:
                    raise HTTPException(status_code=502, detail="Kling вернул некорректный размер файла.") from exc
            for chunk in response.iter_bytes(1024 * 1024):
                if not chunk:
                    continue
                size += len(chunk)
                if size > MAX_RESULT_BYTES:
                    raise HTTPException(status_code=413, detail="Видео превышает лимит медиатеки 50 МБ.")
                spool.write(chunk)
        if size < 12:
            raise HTTPException(status_code=502, detail="Kling вернул пустой или повреждённый MP4.")
        spool.seek(0)
        header = spool.read(12)
        if header[4:8] != b"ftyp":
            raise HTTPException(status_code=415, detail="Содержимое результата не является MP4.")
        spool.seek(0)
        return spool, size
    except HTTPException:
        spool.close()
        raise
    except httpx.HTTPError as exc:
        spool.close()
        raise HTTPException(status_code=503, detail="Не удалось безопасно получить готовое видео Kling.") from exc
    finally:
        if own_client:
            active.close()


def store_generated_kling_video(
    settings: Settings, *, owner_id: str, generation_job_id: str,
    video_url: str, rights_confirmed: bool, project_id: str | None = None,
    likeness_consent: bool = False, voice_consent: bool = False,
) -> dict:
    """Persist a generated MP4 privately and attach immutable generation provenance."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Приватная медиатека не настроена.")
    try:
        owner = UUID(owner_id)
        job = UUID(generation_job_id)
        provenance = build_asset_provenance(
            str(owner), "video", "generated", generation_job_id=str(job),
            rights_confirmed=rights_confirmed,
            likeness_consent=likeness_consent,
            voice_consent=voice_consent,
        )
    except (TypeError, ValueError, AttributeError) as exc:
        raise HTTPException(status_code=403, detail="Не подтверждены права или согласия для сохранения результата.") from exc
    if rights_confirmed is not True:
        raise HTTPException(status_code=403, detail="Подтвердите права на материалы видеогенерации.")
    verified_project_id = ensure_project_owned(settings, str(owner), project_id)

    spool, size = download_kling_mp4(video_url)
    object_path = f"{owner}/generated/{job}.mp4"
    safe_name = f"kling-{str(job)[:8]}.mp4"
    base = settings.supabase_url.rstrip("/")
    headers = service_role_headers(settings.supabase_service_role_key, prefer=None)
    encoded_path = quote(object_path, safe="/")
    storage_url = f"{base}/storage/v1/object/{_BUCKET}/{encoded_path}"
    metadata_url = f"{base}/rest/v1/media_assets"
    try:
        # Idempotent replay: return only a matching owner/job metadata record.
        with httpx.Client(timeout=12.0, trust_env=False, follow_redirects=False) as client:
            existing = client.get(
                metadata_url,
                params={
                    "select": _MEDIA_SELECT,
                    "owner_id": f"eq.{owner}",
                    "storage_path": f"eq.{object_path}",
                    "generation_job_id": f"eq.{job}",
                    "limit": "1",
                },
                headers=headers,
            )
            existing.raise_for_status()
            rows = existing.json()
            if isinstance(rows, list) and rows:
                from app.services.media_service import _public_asset
                return _public_asset(rows[0])

            spool.seek(0)
            stored = client.post(
                storage_url,
                content=_file_chunks(spool),
                headers={
                    **headers,
                    "Content-Type": "video/mp4",
                    "Content-Length": str(size),
                    "x-upsert": "true",
                },
            )
            stored.raise_for_status()
            try:
                inserted = client.post(
                    metadata_url,
                    params={"select": _MEDIA_SELECT, "on_conflict": "owner_id,storage_path"},
                    json={
                        "owner_id": str(owner),
                        "project_id": str(verified_project_id) if verified_project_id else None,
                        "generation_job_id": str(job),
                        "file_name": safe_name,
                        "file_type": "video/mp4",
                        "storage_path": object_path,
                        "metadata": {
                            "size_bytes": size,
                            "category": "video",
                            "moderation_status": "pending",
                            "provenance": provenance,
                            "provider": "kling",
                            "model": "kling-4.0-omni",
                        },
                    },
                    headers={
                        **headers,
                        "Content-Type": "application/json",
                        "Prefer": "resolution=ignore-duplicates,return=representation",
                    },
                )
                inserted.raise_for_status()
                result = inserted.json()
                if not isinstance(result, list) or not result:
                    raise ValueError("generated_video_metadata_missing")
                from app.services.media_service import _public_asset
                return _public_asset(result[0])
            except Exception:
                # A concurrent idempotent writer may have inserted the metadata
                # after our first lookup. Preserve its object if the row now exists.
                try:
                    check = client.get(
                        metadata_url,
                        params={
                            "select": _MEDIA_SELECT,
                            "owner_id": f"eq.{owner}",
                            "storage_path": f"eq.{object_path}",
                            "generation_job_id": f"eq.{job}",
                            "limit": "1",
                        },
                        headers=headers,
                    )
                    check.raise_for_status()
                    rows = check.json()
                    if isinstance(rows, list) and rows:
                        from app.services.media_service import _public_asset
                        return _public_asset(rows[0])
                    # Keep any uploaded object private. A later retry can safely
                    # upsert the same job-scoped object and repair its metadata.
                except httpx.HTTPError:
                    # Leave a private orphan for reconciliation rather than risk
                    # deleting a result whose metadata lookup itself failed.
                    pass
                raise
    except HTTPException:
        raise
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 409:
            raise HTTPException(status_code=409, detail="Видео уже сохраняется; повторите проверку медиатеки.") from exc
        raise HTTPException(status_code=503, detail="Не удалось сохранить видео в приватную медиатеку.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Не удалось сохранить видео в приватную медиатеку.") from exc
    finally:
        spool.close()


def _file_chunks(file_obj, chunk_size: int = 1024 * 1024):
    while True:
        chunk = file_obj.read(chunk_size)
        if not chunk:
            return
        yield chunk
