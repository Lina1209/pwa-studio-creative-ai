"""Gemini Developer API speech synthesis adapter.

This provider is invoked only by the authenticated, quote-first speech service.
It never exposes credentials or provider response bodies to browser clients.
"""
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


@dataclass(frozen=True)
class SpeechAudio:
    content: bytes
    mime_type: str
    model: str


def _decode_audio(encoded: object, mime_type: object = "audio/wav") -> tuple[bytes, str]:
    if not isinstance(encoded, str) or not encoded:
        raise SpeechProviderError("Speech provider response did not contain audio data.")
    try:
        audio = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SpeechProviderError("Speech provider returned invalid audio data.") from exc
    if not audio:
        raise SpeechProviderError("Speech provider returned an empty audio file.")
    normalized_mime = str(mime_type or "audio/wav").lower()
    if not normalized_mime.startswith("audio/"):
        raise SpeechProviderError("Speech provider returned an unsupported media type.")
    return audio, normalized_mime


def _audio_part(payload: dict) -> tuple[bytes, str]:
    """Extract audio from the Gemini Interactions REST response.

    The REST API's documented single-response field is output_audio.data.
    Some streamed/step-shaped responses expose the same payload under steps.
    """
    direct_audio = payload.get("output_audio")
    if isinstance(direct_audio, dict):
        return _decode_audio(
            direct_audio.get("data"),
            direct_audio.get("mime_type") or direct_audio.get("mimeType") or "audio/wav",
        )

    """Extract audio from the Gemini Interactions REST response.

    The Interactions API returns audio in steps[].content[] items with type
    "audio" and base64 data. The candidates/inlineData shape belongs to the
    older generateContent API and is retained only as a defensive fallback.
    """
    steps = payload.get("steps")
    if isinstance(steps, list):
        for step in steps:
            if not isinstance(step, dict):
                continue
            content = step.get("content")
            if not isinstance(content, list):
                continue
            for item in content:
                if not isinstance(item, dict) or item.get("type") != "audio":
                    continue
                return _decode_audio(
                    item.get("data"),
                    item.get("mime_type") or item.get("mimeType") or "audio/wav",
                )

    try:
        candidates = payload["candidates"]
        parts = candidates[0]["content"]["parts"]
    except (KeyError, IndexError, TypeError):
        raise SpeechProviderError("Speech provider returned no audio output.")

    for part in parts:
        if not isinstance(part, dict):
            continue
        inline = part.get("inlineData") or part.get("inline_data")
        if not isinstance(inline, dict):
            continue
        encoded = inline.get("data")
        mime_type = inline.get("mimeType") or inline.get("mime_type") or "audio/wav"
        return _decode_audio(encoded, mime_type)

    raise SpeechProviderError("Speech provider response did not contain audio output.")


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
    if model not in {"gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"}:
        raise SpeechProviderError("Configured speech model is not a supported Gemini TTS model.")

    # Gemini 3.8 TTS uses the Interactions API, not models:generateContent.
    # The model detects the spoken language from the transcript automatically.
    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    body = {
        "model": model,
        "input": [{
            "type": "user_input",
            "content": [{
                "type": "text",
                "text": transcript,
                "annotations": [{
                    "type": "speech_metadata",
                    "style": style,
                }],
            }],
        }],
        "response_format": {"type": "audio"},
        "generation_config": {
            "speech_config": [{"voice": voice}],
        },
    }
    try:
        with httpx.Client(timeout=httpx.Timeout(90.0, connect=10.0)) as client:
            response = client.post(
                url,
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
        raise SpeechProviderError(
            f"Gemini speech request failed with HTTP {exc.response.status_code}."
        ) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise SpeechProviderError("Gemini speech service is temporarily unavailable.") from exc

    audio, mime_type = _audio_part(data)
    return SpeechAudio(content=audio, mime_type=mime_type, model=model)
