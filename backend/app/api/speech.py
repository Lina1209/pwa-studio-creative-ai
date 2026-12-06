from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from app.services.auth import StudioUser, get_current_user
from app.services.moderation_service import ensure_user_not_suspended
from app.services.speech_media import MediaValidationError, validate_audio_duration
from app.services.speech_quota import (
    SpeechQuotaDuplicate,
    SpeechQuotaExceeded,
    SpeechQuotaUnavailable,
    check_stt_quota_storage,
    release_stt_request,
    reserve_stt_request,
)
from app.services.speech_service import (
    SpeechProviderError,
    SpeechProviderRateLimitError,
    transcribe_with_deepgram,
)


def build_speech_router(settings) -> APIRouter:
    router = APIRouter()

    @router.get(f"{settings.api_prefix}/speech/quota/health")
    async def speech_quota_health():
        # Diagnostic endpoint exists only on isolated test deployments.
        # It pings Redis; it does not reserve quota, accept audio, or call a provider.
        if settings.app_env != "test":
            raise HTTPException(status_code=404, detail="Not found.")
        try:
            await check_stt_quota_storage(settings)
        except SpeechQuotaUnavailable as exc:
            cause = exc.__cause__
            cause_name = type(cause).__name__ if cause is not None else "UnknownError"
            safe_categories = {
                "AuthenticationError": "authentication_error",
                "AuthorizationError": "authorization_error",
                "ConnectionError": "connection_error",
                "TimeoutError": "timeout",
                "BusyLoadingError": "server_loading",
                "ResponseError": "redis_response_error",
                "InvalidResponse": "invalid_response",
                "OSError": "network_error",
                "TimeoutError": "timeout",
                "ValueError": "invalid_configuration",
            }
            category = safe_categories.get(cause_name, "redis_unavailable")
            stage = getattr(exc, "diagnostic_stage", None) or "unknown"
            raise HTTPException(
                status_code=503,
                detail={
                    "message": "Хранилище лимитов недоступно.",
                    "diagnostic_category": category,
                    "diagnostic_stage": stage,
                    "provider_called": False,
                },
            ) from exc
        return {"status": "ok", "redis": "connected", "provider_called": False}

    @router.post(f"{settings.api_prefix}/speech/quota/self-test")
    async def speech_quota_self_test(user: StudioUser = Depends(get_current_user)):
        # Authenticated, test-only diagnostic. Uses a unique Redis namespace per run.
        # It never accepts audio, touches production quota keys, or calls an STT provider.
        if settings.app_env != "test":
            raise HTTPException(status_code=404, detail="Not found.")

        diagnostic_id = str(uuid4())
        key_prefix = f"pwa:{{stt-selftest:{diagnostic_id}}}"
        request_id = str(uuid4())
        lock_token = None
        try:
            lock_token = await reserve_stt_request(
                settings, user.user_id, request_id, key_prefix=key_prefix
            )
            try:
                await reserve_stt_request(
                    settings, user.user_id, request_id, key_prefix=key_prefix
                )
            except SpeechQuotaDuplicate:
                duplicate_rejected = True
            else:
                duplicate_rejected = False
            return {
                "status": "ok" if duplicate_rejected else "failed",
                "reservation_succeeded": True,
                "duplicate_rejected": duplicate_rejected,
                "lock_release_attempted": True,
                "provider_called": False,
                "audio_received": False,
            }
        except SpeechQuotaExceeded as exc:
            raise HTTPException(status_code=429, detail="Тестовая проверка ограничена лимитом.") from exc
        except SpeechQuotaUnavailable as exc:
            raise HTTPException(status_code=503, detail="Хранилище лимитов недоступно.") from exc
        finally:
            if lock_token is not None:
                await release_stt_request(
                    settings, user.user_id, lock_token, key_prefix=key_prefix
                )

    @router.post(f"{settings.api_prefix}/speech/transcriptions/live")
    async def live_speech_transcription(
        request: Request,
        external_stt_consent: str | None = Header(default=None, alias="X-External-STT-Consent"),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        user: StudioUser = Depends(get_current_user),
    ):
        # This provider pilot is intentionally restricted to the isolated test environment.
        if settings.app_env != "test" or not settings.stt_live_enabled:
            raise HTTPException(status_code=503, detail="Живое распознавание речи отключено.")
        if settings.stt_provider != "deepgram" or not settings.deepgram_api_key:
            raise HTTPException(status_code=503, detail="Провайдер распознавания не настроен.")
        if external_stt_consent != "true":
            raise HTTPException(
                status_code=400,
                detail="Для отправки аудио внешнему сервису требуется отдельное подтверждение.",
            )

        if settings.supabase_service_role_key:
            ensure_user_not_suspended(settings, user.user_id, "assistant")
        elif settings.app_env != "test":
            raise HTTPException(status_code=503, detail="Moderation storage is not configured.")

        if idempotency_key:
            try:
                request_id = str(UUID(idempotency_key))
            except (ValueError, TypeError, AttributeError) as exc:
                raise HTTPException(status_code=400, detail="Некорректный Idempotency-Key.") from exc
        else:
            request_id = str(uuid4())

        allowed_types = {
            "audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg",
            "audio/wav", "audio/x-wav", "audio/aac", "audio/3gpp",
        }
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type not in allowed_types:
            raise HTTPException(status_code=415, detail="Формат аудио не поддерживается.")

        # Client duration is deliberately ignored: it is untrusted input.
        declared_length = request.headers.get("content-length")
        if declared_length:
            try:
                if int(declared_length) > settings.stt_max_audio_bytes:
                    raise HTTPException(status_code=413, detail="Аудиозапись превышает допустимый размер.")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail="Некорректный размер аудио.") from exc

        audio = bytearray()
        async for chunk in request.stream():
            audio.extend(chunk)
            if len(audio) > settings.stt_max_audio_bytes:
                raise HTTPException(status_code=413, detail="Аудиозапись превышает допустимый размер.")
        if not audio:
            raise HTTPException(status_code=400, detail="Аудиозапись пуста.")

        try:
            duration_seconds = await validate_audio_duration(
                bytes(audio), max_seconds=settings.stt_max_audio_seconds
            )
        except MediaValidationError as exc:
            raise HTTPException(
                status_code=400,
                detail="Не удалось проверить аудиозапись или её длительность превышает лимит.",
            ) from exc

        # Reserve shared quota only after validation and immediately before the provider call.
        try:
            lock_token = await reserve_stt_request(settings, user.user_id, request_id)
        except SpeechQuotaDuplicate as exc:
            raise HTTPException(status_code=409, detail="Этот запрос STT уже был принят.") from exc
        except SpeechQuotaExceeded as exc:
            raise HTTPException(status_code=429, detail="Лимит запросов распознавания достигнут.") from exc
        except SpeechQuotaUnavailable as exc:
            raise HTTPException(
                status_code=503,
                detail="Защита лимитов распознавания временно недоступна; запрос не отправлен.",
            ) from exc

        try:
            transcript = await transcribe_with_deepgram(settings, bytes(audio), media_type)
        except SpeechProviderRateLimitError as exc:
            raise HTTPException(status_code=429, detail="Лимит запросов STT-провайдера достигнут.") from exc
        except SpeechProviderError as exc:
            raise HTTPException(status_code=502, detail="Сервис распознавания временно недоступен.") from exc
        finally:
            await release_stt_request(settings, user.user_id, lock_token)

        return {
            "mode": "live",
            "provider": "deepgram",
            "transcript": transcript,
            "bytes_received": len(audio),
            "duration_seconds": duration_seconds,
            "request_id": request_id,
        }

    return router
