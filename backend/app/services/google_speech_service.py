import io
import json
import logging
import wave

from fastapi import HTTPException

from app.core.config import Settings

logger = logging.getLogger(__name__)

MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_DURATION_SECONDS = 60
SUPPORTED_LANGUAGES = {"ru-RU", "kk-KZ"}


def validate_language_code(language_code: str) -> None:
    if language_code not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=422, detail="Поддерживаются языки ru-RU и kk-KZ.")


def inspect_wav(audio_bytes: bytes) -> dict:
    """Validate PCM WAV before any paid provider reservation and return billing metadata."""
    if not isinstance(audio_bytes, bytes) or not audio_bytes or len(audio_bytes) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=413, detail="Аудиофайл должен быть не больше 10 МБ.")
    try:
        with wave.open(io.BytesIO(audio_bytes), "rb") as wav:
            channels = wav.getnchannels()
            sample_width = wav.getsampwidth()
            sample_rate = wav.getframerate()
            frame_count = wav.getnframes()
            duration = frame_count / float(sample_rate) if sample_rate else 0
            if (
                wav.getcomptype() != "NONE"
                or channels not in {1, 2}
                or sample_width != 2
                or sample_rate < 8000
                or sample_rate > 48000
                or duration <= 0
                or duration > MAX_DURATION_SECONDS
            ):
                raise HTTPException(
                    status_code=422,
                    detail="Нужен PCM WAV: 16 бит, 8–48 кГц, до 60 секунд, 1–2 канала.",
                )
    except (wave.Error, EOFError, OSError) as exc:
        raise HTTPException(status_code=422, detail="Не удалось прочитать WAV-файл.") from exc
    return {
        "channels": channels,
        "sample_rate_hertz": sample_rate,
        "duration_seconds": duration,
    }


def ensure_google_speech_enabled(settings: Settings) -> None:
    if not settings.google_speech_enabled or not settings.google_speech_paid_requests_enabled:
        raise HTTPException(status_code=503, detail="Распознавание речи пока отключено владельцем студии.")


def transcribe_wav(settings: Settings, audio_bytes: bytes, language_code: str) -> dict:
    """Transcribe a short PCM WAV only; paid Google calls require two server flags."""
    ensure_google_speech_enabled(settings)
    validate_language_code(language_code)
    metadata = inspect_wav(audio_bytes)
    channels = metadata["channels"]
    sample_rate = metadata["sample_rate_hertz"]
    duration = metadata["duration_seconds"]

    raw_credentials = settings.google_speech_service_account_json
    if not raw_credentials:
        raise HTTPException(status_code=503, detail="Google Speech не настроен на сервере.")
    try:
        credentials_info = json.loads(raw_credentials)
        if not isinstance(credentials_info, dict) or credentials_info.get("type") != "service_account":
            raise ValueError("Expected service account JSON")
        from google.cloud import speech
        from google.oauth2 import service_account

        credentials = service_account.Credentials.from_service_account_info(
            credentials_info,
            scopes=["https://www.googleapis.com/auth/cloud-platform"],
        )
        client = speech.SpeechClient(credentials=credentials)
        audio = speech.RecognitionAudio(content=audio_bytes)
        config = speech.RecognitionConfig(
            encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=sample_rate,
            language_code=language_code,
            audio_channel_count=channels,
            enable_automatic_punctuation=True,
        )
        response = client.recognize(config=config, audio=audio, timeout=20)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Google Speech transcription failed: error_type=%s", type(exc).__name__)
        raise HTTPException(status_code=502, detail="Сервис распознавания речи временно недоступен.") from exc

    transcript_parts = []
    confidences = []
    for result in response.results:
        if not result.alternatives:
            continue
        alternative = result.alternatives[0]
        transcript_parts.append(alternative.transcript)
        confidence = getattr(alternative, "confidence", None)
        if isinstance(confidence, (int, float)):
            confidences.append(float(confidence))
    return {
        "transcript": " ".join(part.strip() for part in transcript_parts if part.strip()),
        "language": language_code,
        "duration_seconds": round(duration, 2),
        "confidence": round(sum(confidences) / len(confidences), 4) if confidences else None,
        "provider": "google-cloud-speech",
    }
