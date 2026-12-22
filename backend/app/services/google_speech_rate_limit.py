from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.supabase_rest import service_role_headers


def consume_google_speech_rate_limit(settings: Settings, user_id: str) -> None:
    """Consume one atomic server-side Google Speech request slot; fail closed."""
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Защита распознавания речи временно недоступна.")
    try:
        response = httpx.post(
            f"{settings.supabase_url.rstrip('/')}/rest/v1/rpc/consume_google_speech_rate_limit",
            headers=service_role_headers(settings.supabase_service_role_key),
            json={"p_user_id": user_id},
            timeout=8.0,
        )
        response.raise_for_status()
        allowed = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Не удалось проверить лимит распознавания речи.") from exc
    if allowed is not True:
        raise HTTPException(status_code=429, detail="Слишком много запросов распознавания. Повторите через несколько минут.")
