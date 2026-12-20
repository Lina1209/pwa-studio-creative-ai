"""Lease-fenced Kling worker loop.

This module is intentionally not mounted or scheduled in the API process. It is
a worker entry-point primitive for a later isolated deployment. Every provider
submission is preceded by external-task reconciliation, and every durable
mutation is guarded by the queue lease token.
"""
from __future__ import annotations

from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.kling_video_provider import Kling4OmniProvider
from app.services.supabase_rest import service_role_headers
from app.services.video_provider_payload_service import build_kling_video_payload
from app.services.kling_video_result_service import store_generated_kling_video


def _rpc(settings: Settings, name: str, payload: dict):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Очередь видеогенерации не настроена.")
    try:
        with httpx.Client(timeout=12.0, trust_env=False) as client:
            response = client.post(
                f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/{name}",
                json=payload,
                headers=service_role_headers(settings.supabase_service_role_key),
            )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Операция очереди видеогенерации временно недоступна.") from exc


def _get_claimed_job(settings: Settings, job_id: str) -> dict:
    try:
        UUID(job_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Очередь вернула некорректный ID задания.") from exc
    try:
        with httpx.Client(timeout=10.0, trust_env=False) as client:
            response = client.get(
                f"{settings.supabase_url.rstrip('/')}/rest/v1/video_generation_jobs",
                params={
                    "select": "id,owner_id,idempotency_key,provider,provider_job_id,request_snapshot,status",
                    "id": f"eq.{job_id}",
                    "limit": "1",
                },
                headers=service_role_headers(settings.supabase_service_role_key),
            )
            response.raise_for_status()
            rows = response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Не удалось прочитать задание видеогенерации.") from exc
    if not isinstance(rows, list) or len(rows) != 1 or rows[0].get("status") != "processing" or rows[0].get("provider") != "kling":
        raise HTTPException(status_code=409, detail="Задание не находится под действующей арендой worker.")
    return rows[0]


def _rpc_text(settings: Settings, name: str, payload: dict) -> str:
    result = _rpc(settings, name, payload)
    if not isinstance(result, str):
        raise HTTPException(status_code=503, detail="Очередь вернула неожиданный ответ.")
    return result


def run_kling_video_worker_once(
    settings: Settings, *, worker_id: str,
    provider: Kling4OmniProvider | None = None,
) -> dict | None:
    """Claim at most one queued job and advance it without exposing provider URLs."""
    if not settings.kling_video_enabled or not settings.kling_api_key:
        return {"outcome": "disabled", "claimed": False}
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Очередь видеогенерации не настроена.")
    if not isinstance(worker_id, str) or not 1 <= len(worker_id.strip()) <= 100:
        raise HTTPException(status_code=422, detail="Некорректный идентификатор worker.")

    claimed = _rpc(settings, "claim_video_generation_jobs", {
        "p_worker_id": worker_id.strip(), "p_limit": 1, "p_lease_seconds": 120,
    })
    if not isinstance(claimed, list) or not claimed:
        return None
    claim = claimed[0]
    if not isinstance(claim, dict):
        raise HTTPException(status_code=503, detail="Очередь вернула некорректное задание.")
    job_id = str(claim.get("job_id") or "")
    lease_token = str(claim.get("lease_token") or "")
    job = _get_claimed_job(settings, job_id)
    owner_id = str(job.get("owner_id") or "")
    external_id = str(job.get("idempotency_key") or "")
    snapshot = job.get("request_snapshot")
    if (
        not owner_id or not external_id or not isinstance(snapshot, dict)
        or snapshot.get("owner_id") != owner_id
    ):
        raise HTTPException(status_code=403, detail="Снимок видеозадания не совпадает с владельцем записи.")

    kling = provider or Kling4OmniProvider(settings)
    provider_job_id = job.get("provider_job_id")
    try:
        if provider_job_id:
            task = kling.get_status(str(provider_job_id))
        else:
            # A previous worker may have timed out after Kling accepted the task.
            # Reconcile by stable external ID before any new POST.
            task = kling.get_status_by_external_task_id(external_id)
            if task is None:
                payload = build_kling_video_payload(
                    settings, snapshot, idempotency_key=external_id
                )
                receipt = kling.submit(
                    {
                        "prompt": payload["contents"][0]["text"],
                        "duration_seconds": payload["settings"]["duration"],
                        "resolution": payload["settings"]["resolution"],
                        "aspect_ratio": payload["settings"]["aspect_ratio"],
                        "dynamic_range": payload["settings"].get("dynamic_range", "sdr"),
                        "reference_images": [
                            {
                                "base64": item["url"],
                                "mime_type": snapshot["reference_assets"][index]["mime_type"],
                            }
                            for index, item in enumerate(payload["contents"][1:])
                        ],
                    },
                    idempotency_key=external_id,
                )
                task = {
                    "provider_job_id": receipt["provider_job_id"],
                    "status": receipt["status"],
                    "video_url": None,
                }
            provider_job_id = task.get("provider_job_id")
            if not isinstance(provider_job_id, str) or not provider_job_id:
                raise HTTPException(status_code=503, detail="Не удалось подтвердить задачу у Kling.")
            _rpc_text(settings, "record_kling_video_provider_receipt", {
                "p_job_id": job_id,
                "p_worker_id": worker_id.strip(),
                "p_lease_token": lease_token,
                "p_provider_job_id": provider_job_id,
                "p_provider_status": task["status"],
            })
    except HTTPException as exc:
        _rpc_text(settings, "mark_kling_video_generation_uncertain", {
            "p_job_id": job_id, "p_worker_id": worker_id.strip(),
            "p_lease_token": lease_token,
            "p_reason": f"Kling worker stopped safely before confirming task state (HTTP {exc.status_code}).",
        })
        return {"outcome": "uncertain", "job_id": job_id}

    status = task.get("status")
    if status in {"submitted", "processing"}:
        _rpc_text(settings, "defer_kling_video_generation_job", {
            "p_job_id": job_id, "p_worker_id": worker_id.strip(),
            "p_lease_token": lease_token, "p_delay_seconds": 30,
        })
        return {"outcome": "deferred", "job_id": job_id, "provider": "kling"}
    if status == "failed":
        _rpc_text(settings, "mark_kling_video_generation_uncertain", {
            "p_job_id": job_id, "p_worker_id": worker_id.strip(),
            "p_lease_token": lease_token,
            "p_reason": "Kling reported task failure; provider billing outcome requires reconciliation.",
        })
        return {"outcome": "uncertain", "job_id": job_id}
    if status != "succeeded":
        raise HTTPException(status_code=503, detail="Kling ещё не завершил видеозадание.")
    if not isinstance(task.get("video_url"), str):
        _rpc_text(settings, "mark_kling_video_generation_uncertain", {
            "p_job_id": job_id, "p_worker_id": worker_id.strip(),
            "p_lease_token": lease_token,
            "p_reason": "Kling reported success but returned no downloadable MP4 result.",
        })
        return {"outcome": "uncertain", "job_id": job_id}

    consent = snapshot.get("consent", {})
    try:
        asset = store_generated_kling_video(
            settings, owner_id=owner_id, generation_job_id=job_id,
            video_url=task["video_url"],
            rights_confirmed=consent.get("rights_confirmed") is True,
            project_id=snapshot.get("project_id"),
            likeness_consent=consent.get("likeness_consent_confirmed") is True,
            voice_consent=consent.get("voice_consent_confirmed") is True,
        )
    except HTTPException as exc:
        _rpc_text(settings, "mark_kling_video_generation_uncertain", {
            "p_job_id": job_id, "p_worker_id": worker_id.strip(),
            "p_lease_token": lease_token,
            "p_reason": f"Kling video completed but private result storage failed (HTTP {exc.status_code}).",
        })
        return {"outcome": "uncertain", "job_id": job_id}
    asset_id = asset.get("id")
    if not asset_id:
        raise HTTPException(status_code=503, detail="Готовый MP4 сохранён без подтверждённого ID медиаресурса.")
    completion = _rpc(settings, "complete_kling_video_generation_job", {
        "p_job_id": job_id, "p_worker_id": worker_id.strip(),
        "p_lease_token": lease_token, "p_media_asset_id": asset_id,
    })
    if not isinstance(completion, list) or not completion or not isinstance(completion[0], dict):
        raise HTTPException(status_code=503, detail="Не удалось завершить финансовую фиксацию видео.")
    return {
        "outcome": completion[0].get("outcome"),
        "job_id": job_id,
        "media_asset": asset,
        "provider": "kling",
        "provider_url_exposed": False,
    }
