from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_UP
from uuid import UUID, uuid4

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.credit_service import get_credit_balance
from app.services.media_upload_service import ensure_project_owned
from app.services.supabase_rest import service_role_headers
from app.services.token_budget_service import _is_configured_owner

MODEL_ID = "gemini-3.8-flash-lite-tts"
CREDIT_USD_UNIT = Decimal("0.01")
CREDIT_PRICE_VERSION = "usd-cent-v1"
USD_PER_MILLION = Decimal("1000000")
USD_QUANTUM = Decimal("0.000001")
RESERVATION_MARGIN = Decimal("1.25")


def _rate(value: str | None) -> Decimal | None:
    if value is None or not value.strip():
        return None
    try:
        parsed = Decimal(value.strip())
    except (InvalidOperation, ValueError):
        return None
    return parsed if parsed.is_finite() and parsed > 0 else None


def _configured_price(settings: Settings) -> tuple[Decimal, Decimal, str]:
    if not settings.gemini_tts_enabled or not settings.gemini_tts_paid_requests_enabled:
        raise HTTPException(status_code=503, detail="Генерация речи Gemini пока отключена владельцем.")
    if not settings.gemini_tts_service_account_json or not settings.gemini_tts_project_id:
        raise HTTPException(status_code=503, detail="Gemini Enterprise / Vertex AI credentials and project are not configured.")
    input_rate = _rate(settings.gemini_tts_input_rate_usd_per_million)
    audio_rate = _rate(settings.gemini_tts_audio_rate_usd_per_million)
    version = (settings.gemini_tts_price_version or "").strip()
    if input_rate is None or audio_rate is None or not version:
        raise HTTPException(status_code=503, detail="Для Gemini TTS не задан подтверждённый тариф. Запрос остановлен.")
    return input_rate, audio_rate, version


def _validate_request(text: str, voice: str, style: str | None) -> tuple[str, str, str | None]:
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 20000:
        raise HTTPException(status_code=422, detail="Текст должен содержать от 1 до 20 000 символов.")
    if not isinstance(voice, str) or not voice.strip() or len(voice.strip()) > 80:
        raise HTTPException(status_code=422, detail="Некорректное имя голоса.")
    if style is not None and (not isinstance(style, str) or len(style) > 1000):
        raise HTTPException(status_code=422, detail="Описание стиля не должно превышать 1 000 символов.")
    return text.strip(), voice.strip(), style.strip() if style and style.strip() else None


def _estimate(text: str, input_rate: Decimal, audio_rate: Decimal) -> tuple[Decimal, int, int]:
    # Conservative preflight: 1 text token per 2 characters and 1.5 spoken
    # words/second. The 25% margin is applied after both modality estimates.
    input_tokens = max(1, math.ceil(len(text) / 2))
    words = max(1, len(text.split()))
    duration_seconds = min(600, max(5, math.ceil(words / 1.5)))
    audio_tokens = duration_seconds * 25
    raw = (
        Decimal(input_tokens) * input_rate
        + Decimal(audio_tokens) * audio_rate
    ) / USD_PER_MILLION
    reserved = (raw * RESERVATION_MARGIN).quantize(USD_QUANTUM, rounding=ROUND_UP)
    if reserved <= 0:
        reserved = USD_QUANTUM
    return reserved, input_tokens, audio_tokens


def _fingerprint(text: str, voice: str, style: str | None, project_id: str | None,
                 cost: Decimal, credits: int, price_version: str) -> str:
    snapshot = {
        "text": text, "voice": voice, "style": style, "project_id": project_id,
        "model": MODEL_ID, "estimated_cost_usd": str(cost),
        "estimated_credits": credits, "price_version": price_version,
    }
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _rest(settings: Settings, method: str, path: str, *, params=None, body=None, prefer=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Хранилище PWA Studio не настроено.")
    headers = service_role_headers(settings.supabase_service_role_key, prefer=prefer)
    if body is not None:
        headers["Content-Type"] = "application/json"
    try:
        with httpx.Client(timeout=12.0) as client:
            response = client.request(
                method, f"{settings.supabase_url.rstrip('/')}/rest/v1/{path}",
                params=params, json=body, headers=headers,
            )
            response.raise_for_status()
            return response.json() if response.content else []
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=503, detail="Не удалось подтвердить операцию Gemini TTS в хранилище.") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Хранилище Gemini TTS временно недоступно.") from exc


def estimate_speech(
    settings: Settings, owner_id: str, *, text: str, voice: str = "Kore",
    style: str | None = None, project_id: str | None = None,
) -> dict:
    transcript, selected_voice, selected_style = _validate_request(text, voice, style)
    input_rate, audio_rate, price_version = _configured_price(settings)
    verified_project = ensure_project_owned(settings, owner_id, project_id)
    project = str(verified_project) if verified_project else None
    cost, input_tokens, audio_tokens = _estimate(transcript, input_rate, audio_rate)
    credits = max(1, int((cost / CREDIT_USD_UNIT).to_integral_value(rounding=ROUND_UP)))
    owner_exempt = _is_configured_owner(settings, owner_id)
    balance = {"available_credits": 0, "reserved_credits": 0} if owner_exempt else get_credit_balance(settings, owner_id)
    fingerprint = _fingerprint(transcript, selected_voice, selected_style, project, cost, credits, price_version)
    quote_id = str(uuid4())
    _rest(settings, "POST", "speech_generation_quotes", body={
        "quote_id": quote_id, "owner_id": owner_id, "request_fingerprint": fingerprint,
        "model": MODEL_ID, "voice": selected_voice, "style": selected_style,
        "project_id": project, "estimated_cost_usd": str(cost),
        "estimated_credits": credits, "price_version": price_version,
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat(),
    })
    return {
        "quote_id": quote_id, "provider": "Google Gemini", "model": MODEL_ID,
        "voice": selected_voice, "currency": "USD",
        "estimated_cost_usd": str(cost), "estimated_credits": credits,
        "price_version": price_version, "owner_credit_exempt": owner_exempt,
        "available_credits": balance["available_credits"],
        "credits_sufficient": owner_exempt or balance["available_credits"] >= credits,
        "estimated_input_tokens": input_tokens, "estimated_audio_tokens": audio_tokens,
        "provider_configured": bool(settings.gemini_tts_service_account_json and settings.gemini_tts_project_id),
        "can_generate": bool(owner_exempt or balance["available_credits"] >= credits),
        "expires_in_seconds": 300,
    }


def admit_speech(
    settings: Settings, owner_id: str, *, quote_id: str, text: str, voice: str = "Kore",
    style: str | None = None, project_id: str | None = None,
) -> dict:
    transcript, selected_voice, selected_style = _validate_request(text, voice, style)
    input_rate, audio_rate, price_version = _configured_price(settings)
    try:
        quote_uuid = str(UUID(quote_id))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Некорректный quote_id.") from exc
    verified_project = ensure_project_owned(settings, owner_id, project_id)
    project = str(verified_project) if verified_project else None
    cost, _, _ = _estimate(transcript, input_rate, audio_rate)
    credits = max(1, int((cost / CREDIT_USD_UNIT).to_integral_value(rounding=ROUND_UP)))
    fingerprint = _fingerprint(transcript, selected_voice, selected_style, project, cost, credits, price_version)
    owner_exempt = _is_configured_owner(settings, owner_id)
    rows = _rest(settings, "POST", "rpc/admit_speech_generation_job", body={
        "p_owner_id": owner_id, "p_quote_id": quote_uuid,
        "p_request_fingerprint": fingerprint, "p_prompt": transcript,
        "p_voice": selected_voice, "p_style": selected_style,
        "p_project_id": project, "p_owner_credit_exempt": owner_exempt,
    })
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise HTTPException(status_code=503, detail="Финансовое резервирование Gemini TTS не подтверждено.")
    result = rows[0]
    if result.get("outcome") != "admitted":
        raise HTTPException(status_code=409, detail="Эта оценка уже использована. Повторная генерация заблокирована.")
    return {
        "job_id": result.get("job_id"),
        "financial_link_id": result.get("financial_link_id"),
        "quote_id": quote_uuid,
        "owner_credit_exempt": owner_exempt,
        "estimated_cost_usd": str(cost),
        "estimated_credits": 0 if owner_exempt else credits,
        "price_version": price_version,
        "model": MODEL_ID,
        "status": "admitted",
    }


# Durable submission, private media persistence, and conservative reconciliation.
def _patch_job(settings: Settings, owner_id: str, job_id: str, values: dict, *, required: bool = False) -> bool:
    try:
        rows = _rest(settings, "PATCH", "generation_jobs",
            params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
            body=values, prefer="return=representation")
    except Exception as exc:
        if required:
            raise HTTPException(status_code=503, detail="Не удалось подтвердить состояние задания.") from exc
        return False
    updated = isinstance(rows, list) and any(
        isinstance(row, dict) and str(row.get("id")) == str(job_id) for row in rows)
    if required and not updated:
        raise HTTPException(status_code=503, detail="Состояние задания не подтверждено хранилищем.")
    return updated


def generate_and_store_speech(settings: Settings, owner_id: str, *, quote_id: str, text: str,
                              voice: str = "Kore", style: str | None = None,
                              project_id: str | None = None) -> dict:
    import io
    import logging
    from app.services.gemini_tts_provider import generate_speech
    from app.services.media_upload_service import upload_media
    from app.services.creative_job_financial_service import finish_creative_job_financials
    from app.services.authorship_policy import build_asset_provenance

    logger = logging.getLogger(__name__)
    admitted = admit_speech(settings, owner_id, quote_id=quote_id, text=text,
                            voice=voice, style=style, project_id=project_id)
    job_id = admitted["job_id"]
    job_settings = {
        "quote_id": quote_id, "provider": "gemini", "model": MODEL_ID,
        "voice": voice, "style": style, "project_id": project_id,
        "owner_credit_exempt": admitted["owner_credit_exempt"],
        "provider_submission_state": "prepared", "media_link_pending": False,
    }
    # Persist the one-way submission transition before touching the paid provider.
    _patch_job(settings, owner_id, job_id, {
        "settings": {**job_settings, "provider_submission_state": "submitting"},
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }, required=True)
    provider_completed = False
    asset = None
    try:
        generated = generate_speech(settings, text=text, voice=voice, style=style)
        provider_completed = True
        audio_bytes = generated["audio_bytes"]
        asset = upload_media(settings, owner_id, io.BytesIO(audio_bytes),
            f"speech-{job_id}.wav", "audio/wav",
            project_id=project_id, idempotency_key=f"gen-speech:{job_id}")
        _patch_job(settings, owner_id, job_id, {
            "settings": {**job_settings, "provider_submission_state": "completed",
                         "media_asset_id": asset["id"], "media_link_pending": True},
        }, required=True)
        metadata = asset.get("metadata") if isinstance(asset.get("metadata"), dict) else {}
        linked = _rest(settings, "PATCH", "media_assets",
            params={"id": f"eq.{asset['id']}", "owner_id": f"eq.{owner_id}"},
            body={"generation_job_id": job_id, "metadata": {
                **metadata, "source": "gemini_tts", "model": MODEL_ID, "voice": voice,
                "provenance": build_asset_provenance(owner_id, "voice", "generated",
                    generation_job_id=job_id, rights_confirmed=False),
                "duration_seconds": generated["audio"].get("duration_seconds"),
                "sample_rate_hertz": generated["audio"].get("sample_rate_hertz"),
                "price_version": admitted["price_version"],
                "estimated_cost_usd": admitted["estimated_cost_usd"],
            }}, prefer="return=representation")
        if not isinstance(linked, list) or not any(
            isinstance(row, dict) and str(row.get("id")) == str(asset["id"]) for row in linked):
            raise HTTPException(status_code=503, detail="Аудио сохранено, но связь с медиатекой не подтверждена.")
        now = datetime.now(timezone.utc).isoformat()
        _patch_job(settings, owner_id, job_id, {
            "status": "succeeded",
            "settings": {**job_settings, "provider_submission_state": "completed",
                         "media_asset_id": asset["id"], "media_link_pending": False},
            "completed_at": now, "updated_at": now,
        }, required=True)
        # Vertex usage details may be absent; settle the conservative reserved estimate.
        try:
            finish_creative_job_financials(settings, quote_id=quote_id, status="settled",
                actual_cost_usd=float(admitted["estimated_cost_usd"]), cost_basis="estimated",
                note="gemini_tts_completed_estimated_cost_not_provider_receipt")
        except Exception as exc:
            logger.warning("Gemini TTS settlement needs reconciliation: %s", type(exc).__name__)
            try:
                finish_creative_job_financials(settings, quote_id=quote_id, status="uncertain",
                    note="provider_completed_financial_settlement_unconfirmed")
            except Exception:
                pass
        return {"job_id": job_id, "asset_id": asset["id"], "file_name": asset.get("file_name"),
                "file_type": asset.get("file_type"), "duration_seconds": generated["audio"].get("duration_seconds"),
                "provider": "Google Gemini", "model": MODEL_ID,
                "estimated_cost_usd": admitted["estimated_cost_usd"],
                "owner_credit_exempt": admitted["owner_credit_exempt"],
                "message": "Озвучивание сохранено в приватной медиатеке."}
    except Exception:
        # Once submission begins, any unconfirmed outcome is held; never retry automatically.
        try:
            finish_creative_job_financials(settings, quote_id=quote_id,
                status="settled" if provider_completed else "uncertain",
                actual_cost_usd=float(admitted["estimated_cost_usd"]) if provider_completed else None,
                cost_basis="estimated" if provider_completed else "actual",
                note="gemini_tts_storage_or_link_failure" if provider_completed
                     else "gemini_tts_submission_outcome_requires_reconciliation")
        except Exception as exc:
            logger.warning("Gemini TTS financial finalization pending: %s", type(exc).__name__)
        now = datetime.now(timezone.utc).isoformat()
        failure_settings = {**job_settings,
            "provider_submission_state": "completed" if provider_completed else "uncertain",
            "credit_reservation_status": "settled" if provider_completed else "held_for_reconciliation"}
        if asset and asset.get("id"):
            failure_settings.update({"media_asset_id": asset["id"], "media_link_pending": True})
        _patch_job(settings, owner_id, job_id, {
            "status": "failed", "error_code": "gemini_tts_recovery_required",
            "settings": failure_settings, "error_message": "Gemini TTS needs recovery or financial reconciliation.",
            "completed_at": now, "updated_at": now,
        })
        raise


def recover_speech_media_link(settings: Settings, owner_id: str, job_id: str) -> dict:
    from app.services.authorship_policy import build_asset_provenance
    try:
        owner_uuid, job_uuid = UUID(owner_id), UUID(job_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Задание не найдено.") from exc
    jobs = _rest(settings, "GET", "generation_jobs", params={
        "select": "id,status,settings,estimated_cost_usd,kind,provider", "id": f"eq.{job_uuid}",
        "owner_id": f"eq.{owner_uuid}", "limit": "1"})
    if not isinstance(jobs, list) or not jobs:
        raise HTTPException(status_code=404, detail="Задание не найдено.")
    if jobs[0].get("kind") != "speech" or jobs[0].get("provider") != "gemini":
        raise HTTPException(status_code=409, detail="Это не задание Gemini TTS; восстановление запрещено.")
    job_settings = jobs[0].get("settings") if isinstance(jobs[0].get("settings"), dict) else {}
    asset_id = job_settings.get("media_asset_id")
    if not asset_id:
        ops = _rest(settings, "GET", "media_upload_operations", params={
            "select": "media_asset_id,state", "owner_id": f"eq.{owner_uuid}",
            "idempotency_key": f"eq.gen-speech:{job_uuid}", "limit": "1"})
        if isinstance(ops, list) and ops and ops[0].get("state") == "completed":
            asset_id = ops[0].get("media_asset_id")
    if not asset_id:
        raise HTTPException(status_code=409, detail="Завершённая загрузка аудио не найдена; автоматический повтор запрещён.")
    assets = _rest(settings, "GET", "media_assets", params={
        "select": "id,owner_id,generation_job_id,file_type,metadata", "id": f"eq.{asset_id}",
        "owner_id": f"eq.{owner_uuid}", "limit": "1"})
    if not isinstance(assets, list) or not assets:
        raise HTTPException(status_code=404, detail="Файл аудио не найден.")
    asset = assets[0]
    if asset.get("file_type") != "audio/wav":
        raise HTTPException(status_code=409, detail="Для Gemini TTS допустим только сохранённый WAV-файл.")
    if asset.get("generation_job_id") and str(asset["generation_job_id"]) != str(job_uuid):
        raise HTTPException(status_code=409, detail="Файл уже связан с другим заданием.")
    metadata = asset.get("metadata") if isinstance(asset.get("metadata"), dict) else {}
    linked = _rest(settings, "PATCH", "media_assets",
        params={"id": f"eq.{asset_id}", "owner_id": f"eq.{owner_uuid}",
                "or": f"(generation_job_id.is.null,generation_job_id.eq.{job_uuid})"},
        body={"generation_job_id": str(job_uuid), "metadata": {
            **metadata, "source": "gemini_tts",
            "provenance": build_asset_provenance(str(owner_uuid), "voice", "generated",
                generation_job_id=str(job_uuid), rights_confirmed=False)}},
        prefer="return=representation")
    if not isinstance(linked, list) or not linked:
        raise HTTPException(status_code=409, detail="Связь файла с заданием изменилась; требуется повторная проверка.")
    repaired = {**job_settings, "media_asset_id": str(asset_id),
                "media_link_pending": False, "provider_submission_state": "completed"}
    _patch_job(settings, str(owner_uuid), str(job_uuid), {
        "settings": repaired, "status": "succeeded", "error_code": None,
        "error_message": None, "completed_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }, required=True)
    quote_id = job_settings.get("quote_id")
    estimated_cost = jobs[0].get("estimated_cost_usd")
    if quote_id and estimated_cost is not None:
        from app.services.creative_job_financial_service import finish_creative_job_financials
        try:
            finish_creative_job_financials(settings, quote_id=str(quote_id), status="settled",
                actual_cost_usd=float(estimated_cost), cost_basis="estimated",
                note="gemini_tts_recovery_settled_estimated_cost")
        except Exception:
            try:
                finish_creative_job_financials(settings, quote_id=str(quote_id), status="uncertain",
                    note="gemini_tts_media_recovered_financial_settlement_unconfirmed")
            except Exception:
                pass
    return {"job_id": str(job_uuid), "asset_id": str(asset_id), "recovered": True,
            "message": "Связь с аудио восстановлена."}
