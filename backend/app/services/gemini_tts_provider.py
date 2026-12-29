"""Gemini 3.8 Flash-Lite text-to-speech provider adapter.

This module performs no financial admission itself. Callers must complete
server-side authorization, durable job admission, and provider-spend reservation
before invoking generate_speech(). Keep the API key server-side.
"""
from __future__ import annotations

import base64
import binascii
import io
import logging
import wave
from typing import Any

import httpx
from fastapi import HTTPException

from app.core.config import Settings

logger = logging.getLogger(__name__)

MODEL_ID = "gemini-3.8-flash-lite-tts"
API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
MAX_TEXT_CHARS = 20_000
MAX_AUDIO_BYTES = 50 * 1024 * 1024
MAX_AUDIO_SECONDS = 600
DEFAULT_VOICE = "Kore"


def _validate_text(text: str) -> str:
    if not isinstance(text, str):
        raise HTTPException(status_code=422, detail="Текст для озвучивания должен быть строкой.")
    normalized = text.strip()
    if not normalized or len(normalized) > MAX_TEXT_CHARS:
        raise HTTPException(
            status_code=422,
            detail=f"Текст должен содержать от 1 до {MAX_TEXT_CHARS} символов.",
        )
    return normalized


def _validate_wav(data: bytes) -> dict[str, Any]:
    if not isinstance(data, bytes) or not data or len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status_code=502, detail="Gemini вернул пустой или слишком большой аудиофайл.")
    try:
        with wave.open(io.BytesIO(data), "rb") as wav:
            channels = wav.getnchannels()
            sample_width = wav.getsampwidth()
            sample_rate = wav.getframerate()
            frames = wav.getnframes()
            duration = frames / float(sample_rate) if sample_rate else 0.0
            if (
                wav.getcomptype() != "NONE"
                or channels != 1
                or sample_width != 2
                or sample_rate != 24000
                or duration <= 0
                or duration > MAX_AUDIO_SECONDS
            ):
                raise HTTPException(
                    status_code=502,
                    detail="Gemini вернул WAV с неподдерживаемыми параметрами.",
                )
    except (wave.Error, EOFError, OSError) as exc:
        raise HTTPException(status_code=502, detail="Gemini вернул повреждённый WAV-файл.") from exc
    return {
        "duration_seconds": round(duration, 3),
        "channels": channels,
        "sample_rate_hertz": sample_rate,
        "sample_width_bytes": sample_width,
    }


def _extract_audio(payload: dict) -> bytes:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise HTTPException(status_code=502, detail="Gemini не вернул аудиокандидат.")
    content = candidates[0].get("content") if isinstance(candidates[0], dict) else None
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        raise HTTPException(status_code=502, detail="Gemini вернул ответ без аудиоданных.")
    for part in parts:
        inline = part.get("inlineData") or part.get("inline_data") if isinstance(part, dict) else None
        if not isinstance(inline, dict):
            continue
        mime_type = inline.get("mimeType") or inline.get("mime_type")
        encoded = inline.get("data")
        if not isinstance(encoded, str) or (mime_type and mime_type.lower() != "audio/wav"):
            continue
        try:
            return base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=502, detail="Gemini вернул некорректные аудиоданные.") from exc
    raise HTTPException(status_code=502, detail="Gemini не вернул WAV-аудио.")


def _usage(payload: dict) -> dict[str, int] | None:
    """Return modality-specific usage only; aggregate counts are not billable evidence."""
    usage = payload.get("usageMetadata") or payload.get("usage_metadata")
    if not isinstance(usage, dict):
        return None
    input_text = 0
    output_audio = 0
    try:
        for item in usage.get("promptTokensDetails") or usage.get("prompt_tokens_details") or []:
            if isinstance(item, dict) and str(item.get("modality", "")).upper() == "TEXT":
                input_text += int(item.get("tokenCount") or item.get("token_count") or 0)
        for item in usage.get("candidatesTokensDetails") or usage.get("candidates_tokens_details") or []:
            if isinstance(item, dict) and str(item.get("modality", "")).upper() == "AUDIO":
                output_audio += int(item.get("tokenCount") or item.get("token_count") or 0)
    except (TypeError, ValueError):
        return None
    if input_text < 0 or output_audio < 0 or (input_text == 0 and output_audio == 0):
        return None
    return {"input_text_tokens": input_text, "output_audio_tokens": output_audio}


def generate_speech(
    settings: Settings,
    *,
    text: str,
    voice: str = DEFAULT_VOICE,
    style: str | None = None,
    timeout_seconds: float = 60.0,
) -> dict[str, Any]:
    """Generate WAV using the Gemini Developer API Flash-Lite TTS model.

    A timeout/connection loss after submission is ambiguous. The caller must
    mark the financial reservation uncertain and must not retry automatically.
    """
    transcript = _validate_text(text)
    if not settings.gemini_api_key:
        raise HTTPException(status_code=503, detail="Ключ Gemini API не настроен на сервере.")
    if not isinstance(voice, str) or not voice.strip() or len(voice) > 80:
        raise HTTPException(status_code=422, detail="Некорректный голос Gemini.")
    if style is not None and (not isinstance(style, str) or len(style) > 1000):
        raise HTTPException(status_code=422, detail="Описание стиля слишком длинное.")

    part: dict[str, Any] = {"text": transcript}
    if style and style.strip():
        part["speechMetadata"] = {"style": style.strip()}
    request_body = {
        "contents": [{"role": "user", "parts": [part]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"voice": voice.strip()}},
        },
    }
    endpoint = f"{API_BASE}/{MODEL_ID}:generateContent"
    try:
        with httpx.Client(timeout=httpx.Timeout(timeout_seconds, connect=10.0)) as client:
            response = client.post(
                endpoint,
                json=request_body,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": settings.gemini_api_key,
                },
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.TimeoutException as exc:
        logger.warning("Gemini TTS timed out after submission; reservation requires reconciliation")
        raise HTTPException(
            status_code=504,
            detail="Gemini не подтвердил результат вовремя. Повторять запрос автоматически нельзя.",
        ) from exc
    except httpx.HTTPStatusError as exc:
        # A received HTTP response is a definitive provider rejection. Caller
        # may release only after this classification is persisted durably.
        logger.warning("Gemini TTS rejected request: status=%s", exc.response.status_code)
        raise HTTPException(
            status_code=502,
            detail="Gemini отклонил запрос на озвучивание.",
        ) from exc
    except httpx.RequestError as exc:
        logger.warning("Gemini TTS transport failure; provider acceptance may be unknown")
        raise HTTPException(
            status_code=503,
            detail="Не удалось подтвердить ответ Gemini. Требуется сверка финансового резерва.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Gemini вернул некорректный JSON.") from exc

    audio = _extract_audio(payload)
    metadata = _validate_wav(audio)
    return {
        "audio_bytes": audio,
        "mime_type": "audio/wav",
        "file_extension": "wav",
        "model": MODEL_ID,
        "voice": voice.strip(),
        "audio": metadata,
        "usage": _usage(payload),
    }
