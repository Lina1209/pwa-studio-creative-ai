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
        fresh_lock_token = None
        try:
            lock_token = await reserve_stt_request(
                settings, user.user_id, request_id, key_prefix=key_prefix
            )
            # Release before retrying the same idempotency key. This proves that
            # duplicate detection is independent of the active concurrency lease.
            await release_stt_request(
                settings, user.user_id, lock_token, key_prefix=key_prefix
            )
            lock_token = None

            try:
                await reserve_stt_request(
                    settings, user.user_id, request_id, key_prefix=key_prefix
                )
            except SpeechQuotaDuplicate:
                duplicate_rejected = True
            else:
                duplicate_rejected = False

            # A fresh request must be reservable after the prior lease is released.
            fresh_lock_token = await reserve_stt_request(
                settings, user.user_id, str(uuid4()), key_prefix=key_prefix
            )
            lock_release_confirmed = fresh_lock_token is not None
            return {
                "status": "ok" if duplicate_rejected and lock_release_confirmed else "failed",
                "reservation_succeeded": True,
                "duplicate_rejected": duplicate_rejected,
                "lock_release_confirmed": lock_release_confirmed,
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
            if fresh_lock_token is not None:
                await release_stt_request(
                    settings, user.user_id, fresh_lock_token, key_prefix=key_prefix
                )

    @router.post(f"{settings.api_prefix}/speech/quota/limits-self-test")
    async def speech_quota_limits_self_test(user: StudioUser = Depends(get_current_user)):
        # Test-only diagnostic: every reservation uses a unique Redis hash-tag namespace.
        # It never touches production quota keys, accepts audio, or calls a provider.
        if settings.app_env != "test":
            raise HTTPException(status_code=404, detail="Not found.")

        from types import SimpleNamespace

        diagnostic_id = str(uuid4())
        base = f"pwa:{{stt-limits-selftest:{diagnostic_id}}}"
        diagnostic_settings = SimpleNamespace(
            redis_url=settings.redis_url,
            stt_user_window_seconds=settings.stt_user_window_seconds,
            stt_user_window_limit=3,
            stt_global_daily_limit=25,
            stt_concurrency_lease_ms=settings.stt_concurrency_lease_ms,
        )
        user_limit_enforced = False
        global_limit_enforced = False
        concurrency_limit_enforced = False
        try:
            # User window: three reservations fit; the fourth must be rejected.
            for index in range(3):
                token = await reserve_stt_request(
                    diagnostic_settings, user.user_id, str(uuid4()),
                    key_prefix=base + ":user-window",
                )
                await release_stt_request(
                    diagnostic_settings, user.user_id, token,
                    key_prefix=base + ":user-window",
                )
            try:
                await reserve_stt_request(
                    diagnostic_settings, user.user_id, str(uuid4()),
                    key_prefix=base + ":user-window",
                )
            except SpeechQuotaExceeded:
                user_limit_enforced = True

            # Global daily ceiling: 25 distinct diagnostic users fit; the 26th is rejected.
            for index in range(25):
                diagnostic_user = f"global-check-{index}"
                token = await reserve_stt_request(
                    diagnostic_settings, diagnostic_user, str(uuid4()),
                    key_prefix=base + ":global-day",
                )
                await release_stt_request(
                    diagnostic_settings, diagnostic_user, token,
                    key_prefix=base + ":global-day",
                )
            try:
                await reserve_stt_request(
                    diagnostic_settings, "global-check-over-limit", str(uuid4()),
                    key_prefix=base + ":global-day",
                )
            except SpeechQuotaExceeded:
                global_limit_enforced = True

            # Concurrency: keep the first lease; a second request for the same user must fail.
            concurrency_user = f"concurrency-check-{user.user_id}"
            first_token = await reserve_stt_request(
                diagnostic_settings, concurrency_user, str(uuid4()),
                key_prefix=base + ":concurrency",
            )
            try:
                try:
                    await reserve_stt_request(
                        diagnostic_settings, concurrency_user, str(uuid4()),
                        key_prefix=base + ":concurrency",
                    )
                except SpeechQuotaExceeded:
                    concurrency_limit_enforced = True
            finally:
                await release_stt_request(
                    diagnostic_settings, concurrency_user, first_token,
                    key_prefix=base + ":concurrency",
                )

            all_passed = (
                user_limit_enforced and global_limit_enforced and concurrency_limit_enforced
            )
            return {
                "status": "ok" if all_passed else "failed",
                "user_window_limit_enforced": user_limit_enforced,
                "user_window_limit": 3,
                "global_daily_limit_enforced": global_limit_enforced,
                "global_daily_limit": 25,
                "concurrency_limit_enforced": concurrency_limit_enforced,
                "max_concurrent_requests_per_user": 1,
                "provider_called": False,
                "audio_received": False,
            }
        except SpeechQuotaDuplicate as exc:
            raise HTTPException(status_code=409, detail="Диагностический ключ уже использован.") from exc
        except SpeechQuotaExceeded as exc:
            raise HTTPException(status_code=429, detail="Неожиданное ограничение в диагностическом тесте.") from exc
        except SpeechQuotaUnavailable as exc:
            raise HTTPException(status_code=503, detail="Хранилище лимитов недоступно.") from exc

    @router.post(f"{settings.api_prefix}/speech/quota/fail-closed-self-test")
    async def speech_quota_fail_closed_self_test(user: StudioUser = Depends(get_current_user)):
        # Test-only diagnostic: simulate missing shared-storage configuration.
        # This performs no network request, accepts no audio, and never calls a provider.
        if settings.app_env != "test":
            raise HTTPException(status_code=404, detail="Not found.")

        from types import SimpleNamespace

        diagnostic_settings = SimpleNamespace(
            redis_url=None,
            stt_user_window_seconds=settings.stt_user_window_seconds,
            stt_user_window_limit=settings.stt_user_window_limit,
            stt_global_daily_limit=settings.stt_global_daily_limit,
            stt_concurrency_lease_ms=settings.stt_concurrency_lease_ms,
        )
        try:
            await reserve_stt_request(
                diagnostic_settings, user.user_id, str(uuid4()),
                key_prefix=f"pwa:{{stt-failclosed:{uuid4()}}}",
            )
        except SpeechQuotaUnavailable:
            return {
                "status": "ok",
                "missing_storage_config_fails_closed": True,
                "http_status_expected_for_live_request": 503,
                "provider_called": False,
                "audio_received": False,
                "network_request_made": False,
            }
        raise HTTPException(
            status_code=500,
            detail="Fail-closed diagnostic did not reject missing storage configuration.",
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
        # The isolated Render service deliberately carries a fake sentinel, never a
        # provider credential. Reject it before reading the request body so an
        # accidental browser submission cannot forward audio to Deepgram.
        if settings.deepgram_api_key == "TEST_SENTINEL_NOT_A_REAL_PROVIDER_KEY":
            raise HTTPException(status_code=503, detail="Тестовый ключ не является ключом провайдера; аудио не отправлено.")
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
