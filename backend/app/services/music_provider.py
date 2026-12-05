"""Google Lyria music generation through the Gemini Interactions API."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

import httpx

from app.core.config import Settings


MAX_MUSIC_PROMPT_CHARS = 3000
MAX_MUSIC_BYTES = 40 * 1024 * 1024


class MusicProviderError(RuntimeError):
    pass


class MusicSubmissionUncertainError(MusicProviderError):
    """The provider may have accepted the paid request, but no result was received."""

    pass


@dataclass(frozen=True)
class GeneratedMusic:
    content: bytes
    mime_type: str
    model: str
    lyrics: str | None = None


def _decode_audio(value: object) -> bytes:
    if not isinstance(value, str) or not value:
        raise MusicProviderError("Lyria response did not include audio data.")
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise MusicProviderError("Lyria returned invalid audio data.") from exc
    if not data:
        raise MusicProviderError("Lyria returned an empty audio file.")
    if len(data) > MAX_MUSIC_BYTES:
        raise MusicProviderError("Lyria audio exceeds the allowed file size.")
    return data


def _extract_music(payload: dict) -> tuple[bytes, str, str | None]:
    """Read the documented output_audio shortcut or model_output content blocks."""
    output = payload.get("output_audio")
    if isinstance(output, dict) and output.get("data"):
        mime_type = str(output.get("mime_type") or output.get("mimeType") or "audio/mpeg").split(";", 1)[0].strip().lower()
        return _decode_audio(output["data"]), mime_type, payload.get("output_text")

    lyrics: list[str] = []
    audio_data = None
    audio_mime = None
    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for block in step.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "audio" and block.get("data"):
                audio_data = _decode_audio(block["data"])
                audio_mime = str(block.get("mime_type") or block.get("mimeType") or "").split(";", 1)[0].strip().lower()
            elif block.get("type") == "text" and isinstance(block.get("text"), str):
                lyrics.append(block["text"])
    if audio_data is None:
        raise MusicProviderError("Lyria response did not contain a completed audio block.")
    if audio_mime != "audio/mpeg":
        raise MusicProviderError("Lyria returned an unsupported or unspecified audio encoding.")
    return audio_data, audio_mime, "\n".join(lyrics).strip() or None


def generate_lyria_music(settings: Settings, prompt: str, model: str) -> GeneratedMusic:
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= MAX_MUSIC_PROMPT_CHARS:
        raise ValueError("Music prompt must contain 10–3000 characters.")
    if model not in {"lyria-3.5", "lyria-3-clip-preview"}:
        raise ValueError("Unsupported Lyria model.")
    if not settings.gemini_api_key:
        raise MusicProviderError("Gemini API is not configured on the server.")

    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    try:
        with httpx.Client(timeout=httpx.Timeout(300.0, connect=15.0)) as client:
            response = client.post(
                url,
                headers={
                    "x-goog-api-key": settings.gemini_api_key,
                    "Api-Revision": "2026-05-20",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={"model": model, "input": text, "store": False},
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code >= 500:
            raise MusicSubmissionUncertainError(
                f"Lyria submission returned HTTP {exc.response.status_code}; acceptance is uncertain."
            ) from exc
        raise MusicProviderError(f"Lyria request failed with HTTP {exc.response.status_code}.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise MusicSubmissionUncertainError(
            "Lyria submission outcome is unknown; do not submit it again automatically."
        ) from exc

    try:
        audio, mime_type, lyrics = _extract_music(payload)
    except MusicProviderError as exc:
        # A malformed/incomplete response can still follow a successful paid generation.
        raise MusicSubmissionUncertainError(
            "Lyria returned an incomplete result; provider acceptance and billing are uncertain."
        ) from exc
    if mime_type != "audio/mpeg":
        raise MusicSubmissionUncertainError("Lyria returned an unsupported audio encoding after generation; do not resubmit automatically.")
    if not (audio.startswith(b"ID3") or (len(audio) >= 2 and audio[0] == 0xFF and (audio[1] & 0xE0) == 0xE0)):
        raise MusicSubmissionUncertainError("Lyria returned malformed audio after generation; provider billing may have occurred.")
    return GeneratedMusic(content=audio, mime_type=mime_type, model=model, lyrics=lyrics)
