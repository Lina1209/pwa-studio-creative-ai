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


def _audio_part(payload: dict) -> tuple[bytes, str]:
    """Extract the first inline audio candidate without trusting arbitrary URLs."""
    try:
        candidates = payload["candidates"]
        parts = candidates[0]["content"]["parts"]
    except (KeyError, IndexError, TypeError) as exc:
        raise SpeechProviderError("Speech provider returned no audio candidate.") from exc

    for part in parts:
        inline = part.get("inlineData") or part.get("inline_data")
        if not isinstance(inline, dict):
            continue
        encoded = inline.get("data")
        mime_type = inline.get("mimeType") or inline.get("mime_type") or "audio/wav"
        if not isinstance(encoded, str) or not encoded:
            continue
        try:
            audio = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise SpeechProviderError("Speech provider returned invalid audio data.") from exc
        if not audio:
            raise SpeechProviderError("Speech provider returned an empty audio file.")
        normalized_mime = str(mime_type).split(";", 1)[0].strip().lower()
        # Unary generateContent returns a complete WAV file. Headerless audio/l16
        # is a streaming format and must not be mislabeled as a WAV asset.
        if normalized_mime != "audio/wav":
            raise SpeechProviderError("Speech provider returned an unsupported audio encoding.")
        if len(audio) < 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
            raise SpeechProviderError("Speech provider returned invalid WAV container data.")
        return audio, normalized_mime
    raise SpeechProviderError("Speech provider response did not contain inline audio.")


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
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{
            "role": "user",
            "parts": [{
                "text": transcript,
                "speechMetadata": {"style": style},
            }],
        }],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "languageCode": language_code,
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice}
                },
            },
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
