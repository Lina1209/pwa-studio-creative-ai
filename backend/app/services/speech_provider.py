"""Gemini 3.8 TTS adapter using the documented Interactions API.

This provider is invoked only by the authenticated, quote-first speech service.
It never exposes credentials or provider response bodies to browser clients.
"""
from __future__ import annotations

import base64
import binascii
import re
from dataclasses import dataclass

import httpx

from app.core.config import Settings


MAX_SPEECH_TEXT_CHARS = 6000
DEFAULT_VOICE = "Kore"
VOICE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


class SpeechProviderNotConfigured(RuntimeError):
    pass


class SpeechProviderError(RuntimeError):
    pass


class SpeechSubmissionUncertainError(SpeechProviderError):
    """The speech request may have been accepted, but its outcome is unknown."""

    pass


@dataclass(frozen=True)
class SpeechAudio:
    content: bytes
    mime_type: str
    model: str
    usage: dict | None = None


def _decode_wav(encoded: object) -> bytes:
    if not isinstance(encoded, str) or not encoded:
        raise SpeechProviderError("Speech provider returned no audio data.")
    try:
        audio = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SpeechProviderError("Speech provider returned invalid audio data.") from exc
    if len(audio) < 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise SpeechProviderError("Speech provider returned invalid WAV container data.")
    return audio


def _audio_part(payload: dict) -> tuple[bytes, str]:
    """Extract WAV from raw Interactions REST output, never following arbitrary URLs."""
    output_audio = payload.get("output_audio")
    if isinstance(output_audio, dict) and output_audio.get("data"):
        mime_type = str(
            output_audio.get("mime_type") or output_audio.get("mimeType") or "audio/wav"
        ).split(";", 1)[0].strip().lower()
        if mime_type != "audio/wav":
            raise SpeechProviderError("Speech provider returned an unsupported audio encoding.")
        return _decode_wav(output_audio["data"]), mime_type

    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for part in step.get("content") or []:
            if not isinstance(part, dict) or part.get("type") != "audio":
                continue
            mime_type = str(part.get("mime_type") or part.get("mimeType") or "audio/wav")
            mime_type = mime_type.split(";", 1)[0].strip().lower()
            if mime_type != "audio/wav":
                raise SpeechProviderError("Speech provider returned an unsupported audio encoding.")
            return _decode_wav(part.get("data")), mime_type

    raise SpeechProviderError("Speech provider response did not contain an audio output block.")


def generate_gemini_speech(
    settings: Settings,
    text: str,
    *,
    voice: str = DEFAULT_VOICE,
    style: str = "friendly, warm, clear Russian female narration",
    language_code: str = "ru-RU",
) -> SpeechAudio:
    """Synthesize one transcript. This call can incur provider charges."""
    transcript = text.strip() if isinstance(text, str) else ""
    if not transcript or len(transcript) > MAX_SPEECH_TEXT_CHARS:
        raise ValueError(f"Speech text must contain 1–{MAX_SPEECH_TEXT_CHARS} characters.")
    if not VOICE_PATTERN.fullmatch(voice):
        raise ValueError("Unsupported voice identifier.")
    if not isinstance(style, str) or len(style) > 300:
        raise ValueError("Speech style must be at most 300 characters.")
    if not isinstance(language_code, str) or not re.fullmatch(r"[a-z]{2,3}(?:-[A-Z]{2})?", language_code):
        raise ValueError("Language code must be a valid short BCP-47 language tag.")
    if not settings.gemini_api_key:
        raise SpeechProviderNotConfigured("Gemini speech provider is not configured on the server.")

    model = settings.gemini_tts_model.strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,120}", model):
        raise SpeechProviderError("Configured speech model identifier is invalid.")

    # Gemini 3.8 TTS auto-detects language from the verbatim transcript.
    # Turn-level style belongs in speech_metadata annotations, not transcript text.
    content_part = {"type": "text", "text": transcript}
    if style.strip():
        content_part["annotations"] = [{"type": "speech_metadata", "style": style.strip()}]
    body = {
        "model": model,
        "input": [{
            "type": "user_input",
            "content": [content_part],
        }],
        "response_format": {"type": "audio"},
        "generation_config": {
            "speech_config": [{"voice": voice}],
        },
    }

    try:
        with httpx.Client(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
            response = client.post(
                "https://generativelanguage.googleapis.com/v1beta/interactions",
                headers={
                    "x-goog-api-key": settings.gemini_api_key,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json=body,
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        # Do not return provider response bodies or credentials to clients/logs.
        if exc.response.status_code >= 500:
            raise SpeechSubmissionUncertainError(
                f"Gemini speech submission returned HTTP {exc.response.status_code}; acceptance is uncertain."
            ) from exc
        raise SpeechProviderError(
            f"Gemini speech request failed with HTTP {exc.response.status_code}."
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise SpeechSubmissionUncertainError(
            "Gemini speech submission outcome is unknown; do not submit it again automatically."
        ) from exc

    try:
        audio, mime_type = _audio_part(data)
    except SpeechProviderError as exc:
        # The provider responded successfully; malformed/missing audio does not
        # prove rejection and may still incur a charge.
        raise SpeechSubmissionUncertainError(
            "Gemini accepted the speech request but returned no usable audio; reconciliation is required."
        ) from exc
    usage = data.get('usage') if isinstance(data.get('usage'), dict) else None
    return SpeechAudio(content=audio, mime_type=mime_type, model=model, usage=usage)
