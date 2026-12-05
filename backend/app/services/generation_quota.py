"""Atomic quote claims and per-owner generation quota reservations."""
from __future__ import annotations

from fastapi import HTTPException


def _release_quote_claim(settings, owner_id, kind, claim_id, rest_call):
    try:
        rest_call(settings, "POST", "rpc/release_generation_quote_claim",
                  json_body={"p_claim_id": claim_id})
    except Exception:
        # A pending claim expires automatically; never hide the original error.
        pass


def create_job_with_quota(
    settings,
    owner_id: str,
    kind: str,
    limit: int,
    window_seconds: int,
    create_job,
    rest_call,
    *,
    quote_id: str | None = None,
):
    """Atomically claim a quote, reserve quota, create a job and attach both records."""
    quote_claim_id = None
    if quote_id is not None:
        claim = rest_call(
            settings, "POST", "rpc/claim_generation_quote",
            json_body={"p_owner_id": owner_id, "p_kind": kind,
                       "p_quote_id": quote_id, "p_ttl_seconds": 900},
        )
        if not isinstance(claim, dict) or claim.get("allowed") is not True or not claim.get("claim_id"):
            raise HTTPException(status_code=409, detail="Эта оценка уже используется или использована. Рассчитайте стоимость заново.")
        quote_claim_id = claim["claim_id"]

    reservation = None
    try:
        reservation = rest_call(
            settings, "POST", "rpc/reserve_generation_quota",
            json_body={"p_owner_id": owner_id, "p_kind": kind,
                       "p_limit": limit, "p_window_seconds": window_seconds},
        )
        if not isinstance(reservation, dict) or reservation.get("allowed") is not True:
            raise HTTPException(status_code=429, detail="Достигнут лимит генераций. Попробуйте позже.")
        reservation_id = reservation.get("reservation_id")
        if not reservation_id:
            raise HTTPException(status_code=503, detail="Не удалось зарезервировать лимит генерации.")

        job = create_job()
        job_id = job.get("id") if isinstance(job, dict) else None
        if not job_id:
            raise HTTPException(status_code=502, detail="Не удалось создать запись задания генерации.")

        try:
            rest_call(settings, "POST", "rpc/attach_generation_quota_reservation",
                      json_body={"p_reservation_id": reservation_id, "p_job_id": job_id})
        except Exception:
            # The job row is still counted directly by the quota query.
            pass

        if quote_claim_id:
            attached = rest_call(
                settings, "POST", "rpc/attach_generation_quote_claim",
                json_body={"p_claim_id": quote_claim_id, "p_job_id": job_id},
            )
            if attached is not True and attached != [True]:
                # Keep the pending claim until expiry; the persisted job remains a
                # secondary replay guard. Do not release a claim after job creation.
                raise HTTPException(status_code=503, detail="Задание создано, но не удалось закрепить использованную оценку. Повторно не запускайте генерацию; обновите статус задания.")
        return job
    except Exception:
        if quote_claim_id and not (isinstance(reservation, dict) and reservation.get("job_created")):
            _release_quote_claim(settings, owner_id, kind, quote_claim_id, rest_call)
        raise
    finally:
        if isinstance(reservation, dict) and reservation.get("reservation_id"):
            try:
                rest_call(settings, "POST", "rpc/release_generation_quota",
                          json_body={"p_reservation_id": reservation["reservation_id"]})
            except Exception:
                pass
