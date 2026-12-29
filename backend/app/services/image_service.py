from __future__ import annotations
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import base64, binascii, io, json, logging
from uuid import UUID, uuid4
import httpx
from fastapi import HTTPException
from app.core.config import Settings
from app.services.supabase_rest import service_role_headers
from app.services.media_upload_service import upload_media, ensure_project_owned
from app.services.authorship_policy import build_asset_provenance
from app.services.image_provider import generate_gemini_image, ImageProviderError
from app.services.credit_service import get_credit_balance
from app.services.token_budget_service import _is_configured_owner
from app.services.creative_job_financial_service import (
    reserve_creative_job_financials,
    finish_creative_job_financials,
)

logger = logging.getLogger(__name__)

IMAGE_PRICES_USD = {"1K": 0.067, "2K": 0.101}
CREDIT_USD_UNIT = 0.01
CREDIT_PRICE_VERSION = "usd-cent-v1"


def _image_credit_price(estimated_cost_usd: float) -> int:
    # Round up so a fractional cent never underfunds a provider operation.
    from decimal import Decimal, ROUND_CEILING
    return int((Decimal(str(estimated_cost_usd)) / Decimal(str(CREDIT_USD_UNIT))).to_integral_value(rounding=ROUND_CEILING))
REFERENCE_MIMES = {"image/png", "image/jpeg", "image/webp"}

def _headers(settings, content_type=None, prefer=None):
    h = service_role_headers(settings.supabase_service_role_key or "", prefer=prefer)
    h["Accept"] = "application/json"
    if content_type: h["Content-Type"] = content_type
    return h

def _rest(settings, method, path, *, params=None, body=None, timeout=25, prefer=None):
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Private media storage is not configured.")
    try:
        with httpx.Client(timeout=timeout) as client:
            r = client.request(method, f"{settings.supabase_url.rstrip('/')}/rest/v1/{path}",
                               params=params, json=body,
                               headers=_headers(settings, "application/json" if body is not None else None, prefer=prefer))
            r.raise_for_status()
            return r.json() if r.content else None
    except httpx.HTTPStatusError:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Supabase is temporarily unavailable.") from exc

def _reference(value, mime):
    if value is None and mime is None: return None, None, None
    if not value or mime not in REFERENCE_MIMES:
        raise HTTPException(status_code=422, detail="Reference image must be PNG, JPEG or WebP.")
    try: data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Invalid reference image data.") from exc
    if not data or len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Reference image exceeds 5 MiB.")
    return data, mime, sha256(data).hexdigest()

def _fingerprint(prompt, ratio, size, model, ref_hash, cost, credits):
    basis = {"prompt": prompt.strip(), "aspect_ratio": ratio, "image_size": size,
             "model": model, "reference_sha256": ref_hash, "estimated_cost_usd": cost,
             "credit_price_version": CREDIT_PRICE_VERSION, "credits": credits}
    return sha256(json.dumps(basis, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def estimate_image(settings: Settings, owner_id: str, prompt: str, aspect_ratio: str, image_size: str,
                   reference_image_base64=None, reference_image_mime=None):
    prompt = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(prompt) <= 3000:
        raise HTTPException(status_code=422, detail="Prompt must contain 10–3000 characters.")
    if aspect_ratio not in {"1:1", "3:4", "4:3", "9:16", "16:9"} or image_size not in IMAGE_PRICES_USD:
        raise HTTPException(status_code=422, detail="Unsupported image ratio or size.")
    ref, ref_mime, ref_hash = _reference(reference_image_base64, reference_image_mime)
    cost = round(IMAGE_PRICES_USD[image_size] + (0.00056 if ref else 0), 5)
    quote_id = str(uuid4())
    credits = _image_credit_price(cost)
    owner_credit_exempt = _is_configured_owner(settings, owner_id)
    balance = ({"available_credits": 0, "reserved_credits": 0}
               if owner_credit_exempt else get_credit_balance(settings, owner_id))
    credits_sufficient = owner_credit_exempt or balance["available_credits"] >= credits
    fingerprint = _fingerprint(prompt, aspect_ratio, image_size, settings.gemini_image_model, ref_hash, cost, credits)
    try:
        _rest(settings, "POST", "image_generation_quotes", body={
            "quote_id": quote_id, "owner_id": owner_id, "request_fingerprint": fingerprint,
            "model": settings.gemini_image_model, "aspect_ratio": aspect_ratio, "image_size": image_size,
            "estimated_cost_usd": cost,
            "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(),
        })
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=503, detail="Could not save the image quote.") from exc
    return {"quote_id": quote_id, "provider": "Google Gemini", "model": settings.gemini_image_model,
            "currency": "USD", "estimated_cost_usd": cost, "estimated_credits": credits,
            "credit_price_version": CREDIT_PRICE_VERSION, "credit_usd_unit": CREDIT_USD_UNIT,
            "image_size": image_size,
            "aspect_ratio": aspect_ratio, "provider_configured": bool(settings.gemini_api_key),
            "storage_configured": bool(settings.supabase_url and settings.supabase_service_role_key),
            "provider_tier_verified": settings.gemini_api_tier.strip().lower() == "paid",
            "available_credits": balance["available_credits"],
            "owner_credit_exempt": owner_credit_exempt,
            "credits_sufficient": credits_sufficient,
            "can_generate": bool(settings.gemini_api_key and settings.gemini_api_tier.strip().lower() == "paid"
                                  and settings.supabase_url and settings.supabase_service_role_key
                                  and credits_sufficient),
            "reference_image_attached": bool(ref), "expires_in_seconds": 600}

def _consume(settings, owner_id, quote_id, fingerprint, prompt, job_settings):
    try:
        rows = _rest(settings, "POST", "rpc/consume_image_generation_quote", body={
            "p_owner_id": owner_id, "p_quote_id": quote_id, "p_request_fingerprint": fingerprint,
            "p_prompt": prompt.strip(), "p_settings": job_settings,
        })
    except httpx.HTTPStatusError as exc:
        msg = exc.response.text.lower()
        if "image_generation_daily_limit" in msg:
            raise HTTPException(status_code=429, detail="Image generation limit: five attempts per 24 hours.") from exc
        if "image_quote_not_found" in msg:
            raise HTTPException(status_code=404, detail="Image quote not found.") from exc
        if any(x in msg for x in ("already_consumed", "fingerprint_mismatch", "expired")):
            raise HTTPException(status_code=409, detail="Quote expired or already used. Request a new estimate.") from exc
        raise HTTPException(status_code=503, detail="Could not securely consume the image quote.") from exc
    if not isinstance(rows, list) or not rows or not rows[0].get("generation_job_id"):
        raise HTTPException(status_code=503, detail="Quote service returned an invalid job.")
    return rows[0]

def _patch_job(settings, owner_id, job_id, values, *, required=False):
    """Patch a job and verify PostgREST returned the owner-scoped row."""
    try:
        rows = _rest(settings, "PATCH", "generation_jobs",
                     params={"id": f"eq.{job_id}", "owner_id": f"eq.{owner_id}"},
                     body=values, prefer="return=representation")
    except Exception as exc:
        if required:
            raise HTTPException(status_code=502, detail="Could not persist image generation status.") from exc
        return False
    updated = isinstance(rows, list) and any(
        isinstance(row, dict) and str(row.get("id")) == str(job_id) for row in rows
    )
    if required and not updated:
        raise HTTPException(status_code=502, detail="Image generation status was not confirmed by storage.")
    return updated

def generate_and_store_image(settings: Settings, owner_id: str, *, prompt: str, aspect_ratio: str,
                             image_size: str, quote_id: str, reference_image_base64=None,
                             reference_image_mime=None, project_id: str | None = None):
    try: UUID(quote_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Invalid quote ID.") from exc
    ref, ref_mime, ref_hash = _reference(reference_image_base64, reference_image_mime)
    verified_project_id = ensure_project_owned(settings, owner_id, project_id)
    if image_size not in IMAGE_PRICES_USD:
        raise HTTPException(status_code=422, detail="Unsupported image size.")
    if not settings.gemini_api_key or settings.gemini_api_tier.strip().lower() != "paid":
        raise HTTPException(status_code=503, detail="Gemini paid API tier is not verified on the server.")
    cost = round(IMAGE_PRICES_USD[image_size] + (0.00056 if ref else 0), 5)
    credits = _image_credit_price(cost)
    fingerprint = _fingerprint(prompt, aspect_ratio, image_size, settings.gemini_image_model, ref_hash, cost, credits)
    job_settings = {"provider": "gemini", "aspect_ratio": aspect_ratio, "image_size": image_size,
                    "reference_image_sha256": ref_hash, "reference_image_mime": ref_mime,
                    "estimated_credits": credits, "credit_price_version": CREDIT_PRICE_VERSION,
                    "owner_credit_exempt": _is_configured_owner(settings, owner_id),
                    "project_id": str(verified_project_id) if verified_project_id else None}

    # Consume the one-time quote to obtain the durable owner-scoped job ID,
    # then atomically reserve customer credits + provider budget and bind both
    # ledgers to that job before any paid provider request is made.
    consumed = _consume(settings, owner_id, quote_id, fingerprint, prompt, job_settings)
    job_id = str(consumed["generation_job_id"])
    try:
        reserve_creative_job_financials(
            settings, owner_id=owner_id, generation_job_id=job_id,
            quote_id=quote_id, idempotency_key=quote_id, provider="gemini",
            estimated_credits=credits, price_version=CREDIT_PRICE_VERSION,
            estimated_cost_usd=cost, operation_type="image_generation",
            operation_snapshot={
                "provider": "gemini", "model": settings.gemini_image_model,
                "image_size": image_size, "estimated_cost_usd": cost,
                "credits": credits, "credit_price_version": CREDIT_PRICE_VERSION,
                "owner_credit_exempt": _is_configured_owner(settings, owner_id),
                "request_fingerprint": fingerprint,
            },
        )
    except Exception:
        now = datetime.now(timezone.utc).isoformat()
        _patch_job(settings, owner_id, job_id, {
            "status": "failed", "error_code": "financial_reservation_failed",
            "error_message": "Financial reservation could not be confirmed; provider was not called.",
            "completed_at": now, "updated_at": now,
        })
        raise
    provider_call_started = False
    provider_completed = False
    asset = None
    try:
        provider_call_started = True
        generated = generate_gemini_image(settings, prompt, aspect_ratio=aspect_ratio, image_size=image_size,
                                          reference_image=ref, reference_image_mime=ref_mime)
        provider_completed = True
        ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(generated.mime_type)
        if not ext: raise HTTPException(status_code=502, detail="Gemini returned an unsupported image format.")
        asset = upload_media(settings, owner_id, io.BytesIO(generated.content),
                             f"generated-{job_id}.{ext}", generated.mime_type,
                             project_id=str(verified_project_id) if verified_project_id else None,
                             idempotency_key=f"gen-image:{job_id}")
        _patch_job(settings, owner_id, job_id, {"settings": {**job_settings, "quote_id": quote_id,
                    "media_asset_id": asset["id"], "media_link_pending": True}}, required=True)
        metadata = asset.get("metadata") if isinstance(asset.get("metadata"), dict) else {}
        linked_rows = _rest(settings, "PATCH", "media_assets",
              params={"id": f"eq.{asset['id']}", "owner_id": f"eq.{owner_id}"},
              body={"generation_job_id": job_id, "metadata": {**metadata, "source": "gemini_image",
                    "provenance": build_asset_provenance(
                        owner_id, "image", "generated", generation_job_id=job_id,
                        rights_confirmed=False,
                    ),
                    "model": generated.model, "prompt": prompt.strip(), "aspect_ratio": aspect_ratio,
                    "image_size": image_size, "estimated_cost_usd": cost,
                    "estimated_credits": credits, "credit_price_version": CREDIT_PRICE_VERSION,
                    "reference_image_sha256": ref_hash}}, prefer="return=representation")
        if not isinstance(linked_rows, list) or not any(
            isinstance(row, dict) and str(row.get("id")) == str(asset["id"]) for row in linked_rows
        ):
            raise HTTPException(status_code=502, detail="Generated image was uploaded, but its library link was not confirmed.")
        now = datetime.now(timezone.utc).isoformat()
        _patch_job(settings, owner_id, job_id, {"status": "succeeded",
                    "settings": {**job_settings, "quote_id": quote_id, "media_asset_id": asset["id"],
                                 "media_link_pending": False},
                    "completed_at": now, "updated_at": now}, required=True)
        try:
            finish_creative_job_financials(
                settings, quote_id=quote_id, status="settled",
                actual_cost_usd=cost, cost_basis="estimated",
                note="gemini_image_completed_estimated_cost_not_provider_reported_actual",
            )
        except Exception as settlement_error:
            logger.warning("Image completed but combined financial settlement needs reconciliation: error_type=%s",
                           type(settlement_error).__name__)
            try:
                finish_creative_job_financials(
                    settings, quote_id=quote_id, status="uncertain",
                    note="provider_completed_but_financial_settlement_confirmation_failed",
                )
            except Exception:
                pass
        return {"asset_id": asset["id"], "job_id": job_id, "file_name": asset.get("file_name"),
                "file_type": asset.get("file_type"), "file_size_bytes": len(generated.content),
                "provider": "Google Gemini", "model": generated.model, "estimated_cost_usd": cost,
                "credits_charged": 0 if _is_configured_owner(settings, owner_id) else credits,
                "owner_credit_exempt": _is_configured_owner(settings, owner_id),
                "credit_price_version": CREDIT_PRICE_VERSION,
                "reference_image_used": bool(ref),
                "message": "Image generated and saved to your private media library."}
    except Exception as exc:
        # A completed provider response is chargeable even if storage subsequently
        # fails. An ambiguous provider timeout keeps credits reserved for owner review.
        # A definitive provider rejection (invalid request/auth/rate limit) did
        # not produce an image, so release both holds. Transport errors and 5xx
        # remain ambiguous and must be reconciled by an owner.
        definitive_rejection = (isinstance(exc, ImageProviderError)
                                and exc.status_code in {400, 401, 403, 429})
        # Finalize both customer-credit and provider-spend ledgers together.
        # Gemini does not return a billing receipt in this flow, so completed
        # calls are settled at the documented estimate, never mislabeled as
        # provider-reported actual usage.
        financial_status = "held_for_reconciliation"
        try:
            if provider_completed:
                finish_creative_job_financials(
                    settings, quote_id=quote_id, status="settled",
                    actual_cost_usd=cost, cost_basis="estimated",
                    note="provider_completed_storage_or_link_failure_estimated_cost",
                )
                financial_status = "settled"
            elif definitive_rejection or not provider_call_started:
                finish_creative_job_financials(
                    settings, quote_id=quote_id, status="released",
                    note=("provider_definitively_rejected_request" if definitive_rejection
                          else "failed_before_provider_call"),
                )
                financial_status = "released"
            else:
                finish_creative_job_financials(
                    settings, quote_id=quote_id, status="uncertain",
                    note="provider_outcome_requires_reconciliation",
                )
                financial_status = "held_for_reconciliation"
        except Exception as finalization_error:
            logger.warning("Combined creative financial finalization requires reconciliation: error_type=%s",
                           type(finalization_error).__name__)
        now = datetime.now(timezone.utc).isoformat()
        provider_code = None
        if isinstance(exc, ImageProviderError):
            provider_status = exc.status_code
            provider_code = ("gemini_rate_limited" if provider_status == 429 else
                             "gemini_auth_error" if provider_status in (401, 403) else
                             "gemini_unavailable" if provider_status in (408, 425, 500, 502, 503, 504) else
                             "gemini_provider_error")
        error_code = provider_code or ("image_storage_error" if not isinstance(exc, HTTPException)
                                       else "image_generation_rejected")
        failure_settings = {**job_settings, "quote_id": quote_id,
                            "provider_generation_completed": provider_completed,
                            "credit_reservation_status": financial_status}
        if isinstance(asset, dict) and asset.get("id"):
            failure_settings.update({"media_asset_id": asset["id"], "media_link_pending": True})
        _patch_job(settings, owner_id, job_id, {"status": "failed", "error_code": error_code,
                    "settings": failure_settings,
                    "error_message": "Image generation or media storage failed.",
                    "completed_at": now, "updated_at": now})
        if isinstance(exc, HTTPException): raise
        if isinstance(exc, ImageProviderError):
            provider_status = exc.status_code
            api_status = (429 if provider_status == 429 else
                          503 if provider_status in (401, 403, 408, 425, 500, 502, 503, 504) else 502)
            detail = ("Gemini is rate limiting requests. Please wait and retry with a new estimate."
                      if api_status == 429 else
                      "Gemini credentials or provider access need attention."
                      if provider_status in (401, 403) else
                      "Gemini is temporarily unavailable. Please try again later."
                      if api_status == 503 else
                      "Gemini could not process this image request.")
            raise HTTPException(status_code=api_status, detail=detail) from exc
        raise HTTPException(status_code=502, detail="Could not save generated image to private media.") from exc


def recover_image_media_link(settings: Settings, owner_id: str, job_id: str):
    """Idempotently repair the metadata link for an already-uploaded private image."""
    try:
        owner_uuid, job_uuid = UUID(owner_id), UUID(job_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Generation job not found.") from exc

    jobs = _rest(settings, "GET", "generation_jobs", params={
        "select": "id,owner_id,status,settings,actual_cost_usd,estimated_cost_usd",
        "id": f"eq.{job_uuid}", "owner_id": f"eq.{owner_uuid}", "limit": "1",
    })
    if not isinstance(jobs, list) or not jobs:
        raise HTTPException(status_code=404, detail="Generation job not found.")
    job = jobs[0]
    job_settings = job.get("settings") if isinstance(job.get("settings"), dict) else {}
    asset_id = job_settings.get("media_asset_id")
    job_pointer_present = bool(asset_id)

    # The upload ledger is the durable fallback if the first job-pointer PATCH
    # failed after Storage + media_assets were already committed.
    if not asset_id:
        operations = _rest(settings, "GET", "media_upload_operations", params={
            "select": "media_asset_id,state",
            "owner_id": f"eq.{owner_uuid}",
            "idempotency_key": f"eq.gen-image:{job_uuid}",
            "limit": "1",
        })
        if isinstance(operations, list) and operations:
            operation = operations[0]
            if operation.get("state") == "completed":
                asset_id = operation.get("media_asset_id")

    pending_link = job_settings.get("media_link_pending") is True and bool(job_settings.get("media_asset_id"))
    repair_status_only = (job_pointer_present and not pending_link and bool(asset_id)
                          and job.get("status") in {"failed", "processing"})
    ledger_recovery = (not job_pointer_present and bool(asset_id))
    if not pending_link and asset_id and not repair_status_only and not ledger_recovery:
        raise HTTPException(status_code=409, detail="This job has no pending media link to recover.")
    if not asset_id:
        raise HTTPException(status_code=409, detail="The upload ledger has no completed image for this job.")
    try:
        asset_uuid = UUID(str(asset_id))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=409, detail="The recovery pointer is invalid.") from exc

    assets = _rest(settings, "GET", "media_assets", params={
        "select": "id,owner_id,generation_job_id,metadata",
        "id": f"eq.{asset_uuid}", "owner_id": f"eq.{owner_uuid}", "limit": "1",
    })
    if not isinstance(assets, list) or not assets:
        raise HTTPException(status_code=404, detail="The uploaded private image was not found.")
    asset = assets[0]
    linked_job = asset.get("generation_job_id")
    if linked_job and str(linked_job) != str(job_uuid):
        raise HTTPException(status_code=409, detail="The image is already linked to another generation job.")
    if repair_status_only and str(linked_job) != str(job_uuid):
        raise HTTPException(status_code=409, detail="The image link is not confirmed for this generation job.")

    metadata = asset.get("metadata") if isinstance(asset.get("metadata"), dict) else {}
    linked_rows = _rest(settings, "PATCH", "media_assets",
          params={"id": f"eq.{asset_uuid}", "owner_id": f"eq.{owner_uuid}",
                  "or": f"(generation_job_id.is.null,generation_job_id.eq.{job_uuid})"},
          body={"generation_job_id": str(job_uuid),
                "metadata": {
                    **metadata,
                    "source": "gemini_image",
                    # Upload initially stamps origin=uploaded. Once the durable
                    # generation job and completed upload ledger prove this is
                    # generated output, recovery must repair provenance as well
                    # as the foreign-key link.
                    "provenance": build_asset_provenance(
                        str(owner_uuid), "image", "generated",
                        generation_job_id=str(job_uuid), rights_confirmed=False,
                    ),
                },
          }, prefer="return=representation")
    if not isinstance(linked_rows, list) or not linked_rows:
        raise HTTPException(status_code=409, detail="The image link changed concurrently; retry recovery.")

    now = datetime.now(timezone.utc).isoformat()
    repaired_settings = {**job_settings, "media_asset_id": str(asset_uuid),
                         "media_link_pending": False}
    job_filters = {"id": f"eq.{job_uuid}", "owner_id": f"eq.{owner_uuid}"}
    if pending_link:
        job_filters["settings->>media_link_pending"] = "eq.true"
        job_filters["settings->>media_asset_id"] = f"eq.{asset_uuid}"
    elif repair_status_only:
        # The success PATCH may have reached Postgres even if its response was
        # lost; the failure handler can then mark the job failed. Verify the
        # same asset is linked before repairing only the job state.
        job_filters["status"] = "in.(failed,processing)"
        job_filters["settings->>media_asset_id"] = f"eq.{asset_uuid}"
    else:
        # Fallback path: the upload ledger found the completed file, but the
        # initial generation-job pointer PATCH never committed.
        job_filters["settings->>media_asset_id"] = "is.null"
    job_rows = _rest(settings, "PATCH", "generation_jobs",
          params=job_filters,
          body={"settings": repaired_settings, "status": "succeeded",
                "error_code": None, "error_message": None,
                "completed_at": now, "updated_at": now},
          prefer="return=representation")
    if not isinstance(job_rows, list) or not job_rows:
        raise HTTPException(status_code=409, detail="The image is linked, but the job changed concurrently; retry recovery.")
    return {"job_id": str(job_uuid), "asset_id": str(asset_uuid), "recovered": True,
            "message": "Связь с изображением восстановлена. Файл сохранён в приватной медиатеке."}
