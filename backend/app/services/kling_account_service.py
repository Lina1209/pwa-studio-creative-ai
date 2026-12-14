"""Read-only Kling account resource-package balance lookup.

This endpoint never submits a generation task and never reserves or settles credits.
"""
from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock
from time import monotonic, time
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException

from app.core.config import Settings

_CACHE_TTL_SECONDS = 60.0
_CACHE_LOCK = Lock()
_CACHE_VALUE: dict | None = None
_CACHE_AT = 0.0


def _reset_cache_for_tests() -> None:
    global _CACHE_VALUE, _CACHE_AT
    with _CACHE_LOCK:
        _CACHE_VALUE = None
        _CACHE_AT = 0.0


def _safe_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number < 0 or number == float("inf") or number != number:
        return None
    return number


def _timestamp(value):
    number = _safe_number(value)
    if number is None:
        return None
    try:
        return datetime.fromtimestamp(number / 1000, tz=timezone.utc).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _normalize_package(item: dict) -> dict:
    return {
        "name": str(item.get("resource_pack_name") or "")[:160],
        "type": str(item.get("resource_pack_type") or "")[:40],
        "tier": str(item.get("resource_pack_tier") or "")[:40],
        "models": str(item.get("resource_pack_applicable_models") or "")[:240],
        "total_quantity": _safe_number(item.get("total_quantity")),
        "remaining_quantity": _safe_number(item.get("remaining_quantity")),
        "purchase_time": _timestamp(item.get("purchase_time")),
        "effective_time": _timestamp(item.get("effective_time")),
        "expires_at": _timestamp(item.get("invalid_time")),
        "status": str(item.get("status") or "")[:40],
    }


def get_kling_account_balance(settings: Settings) -> dict:
    """Return cached package balances from Kling's free account-usage endpoint."""
    global _CACHE_VALUE, _CACHE_AT

    if not settings.kling_api_key:
        raise HTTPException(status_code=503, detail="Ключ Kling API не настроен на сервере.")
    parsed = urlparse(settings.kling_api_base_url)
    if parsed.scheme != "https" or parsed.hostname != "api-singapore.klingai.com" or parsed.port is not None or parsed.username is not None or parsed.password is not None or parsed.path not in ("", "/"):
        raise HTTPException(status_code=503, detail="Адрес Kling API не прошёл проверку безопасности.")

    with _CACHE_LOCK:
        now = monotonic()
        if _CACHE_VALUE is not None and now - _CACHE_AT < _CACHE_TTL_SECONDS:
            return dict(_CACHE_VALUE)

        end_ms = int(time() * 1000)
        # Resource packs may remain valid for months; a 2-year purchase window
        # avoids hiding older packages that are still active.
        start_ms = end_ms - (730 * 24 * 60 * 60 * 1000)
        try:
            response = httpx.get(
                f"{settings.kling_api_base_url.rstrip('/')}/account/costs",
                headers={
                    "Authorization": f"Bearer {settings.kling_api_key}",
                    "Content-Type": "application/json",
                },
                params={"start_time": start_ms, "end_time": end_ms},
                timeout=8.0,
                follow_redirects=False,
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError):
            raise HTTPException(status_code=503, detail="Не удалось получить данные баланса Kling. Повторите позже.")

        if not isinstance(body, dict) or body.get("code") != 0:
            raise HTTPException(status_code=503, detail="Kling не подтвердил запрос баланса.")
        data = body.get("data")
        if not isinstance(data, dict) or data.get("code", 0) != 0:
            raise HTTPException(status_code=503, detail="Kling вернул некорректные данные баланса.")
        packages = data.get("resource_pack_subscribe_infos")
        if not isinstance(packages, list):
            raise HTTPException(status_code=503, detail="Формат ответа баланса Kling изменился.")

        result = {
            "provider": "kling",
            "source": "Kling API account/costs",
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "balance_delay_notice": "Остаток пакетов может обновляться с задержкой до 12 часов.",
            "packages": [_normalize_package(item) for item in packages if isinstance(item, dict)][:100],
        }
        _CACHE_VALUE = result
        _CACHE_AT = monotonic()
        return dict(result)
