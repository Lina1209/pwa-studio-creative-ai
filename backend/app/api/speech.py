from uuid import uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from app.services.auth import StudioUser, get_current_user
from app.services.moderation_service import ensure_user_not_suspended
from app.services.speech_service import (
    SpeechProviderError,
    SpeechProviderRateLimitError,
    transcribe_with_deepgram,
)


def build_speech_router(settings) -> APIRouter:
    router = APIRouter()

    @router.post(f"{settings.api_prefix}/speech/transcriptions/live")
    async def live_speech_transcription(
        request: Request,
        external_stt_consent: str | None = Header(default=None, alias="X-External-STT-Consent"),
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

        # The isolated test service has no service-role key or DB access.
        # In test mode only, suspension storage is therefore unavailable.
        if settings.supabase_service_role_key:
            ensure_user_not_suspended(settings, user.user_id, "assistant")
        elif settings.app_env != "test":
            raise HTTPException(status_code=503, detail="Moderation storage is not configured.")

        allowed_types = {
            "audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg",
            "audio/wav", "audio/x-wav", "audio/aac", "audio/3gpp",
        }
        media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if media_type not in allowed_types:
            raise HTTPException(status_code=415, detail="Формат аудио не поддерживается.")

        # This duration is a client hint, not a server-verified media measurement.
        duration_hint = request.headers.get("x-audio-duration-ms")
        if duration_hint is None:
            raise HTTPException(status_code=400, detail="Не указана длительность аудиозаписи.")
        try:
            duration_value = int(duration_hint)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Некорректная длительность аудио.") from exc
        if duration_value < 1 or duration_value > settings.stt_max_audio_seconds * 1000:
            raise HTTPException(status_code=400, detail="Запись должна быть не длиннее установленного лимита.")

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
            transcript = await transcribe_with_deepgram(settings, bytes(audio), media_type)
        except SpeechProviderRateLimitError as exc:
            raise HTTPException(status_code=429, detail="Лимит запросов STT-провайдера достигнут.") from exc
        except SpeechProviderError as exc:
            raise HTTPException(status_code=502, detail="Сервис распознавания временно недоступен.") from exc

        # Audio bytes are held only in request memory and are never persisted or logged.
        return {
            "mode": "live",
            "provider": "deepgram",
            "transcript": transcript,
            "bytes_received": len(audio),
            "request_id": str(uuid4()),
        }

    return router
