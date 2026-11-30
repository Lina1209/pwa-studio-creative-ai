"""Isolated Gemini image provider adapter; no routes, storage, or billing side effects."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

import httpx

from app.core.config import Settings


MAX_IMAGE_BYTES = 18 * 1024 * 1024
MAX_REFERENCE_IMAGE_BYTES = 5 * 1024 * 1024
ALLOWED_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}
ALLOWED_ASPECT_RATIOS = {"1:1", "3:4", "4:3", "9:16", "16:9"}
ALLOWED_IMAGE_SIZES = {"1K", "2K", "4K"}


class ImageProviderError(RuntimeError):
    """Safe provider error without credentials or raw provider response bodies."""


@dataclass(frozen=True)
class GeneratedImage:
    content: bytes
    mime_type: str
    model: str


def _sniff_image_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _decode_image(value: object, mime_type: object) -> bytes:
    if not isinstance(value, str) or not value:
        raise ImageProviderError("Gemini response did not include image data.")
    if not isinstance(mime_type, str) or mime_type not in ALLOWED_IMAGE_MIME_TYPES:
        raise ImageProviderError("Gemini returned an unsupported image format.")
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageProviderError("Gemini returned invalid image data.") from exc
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ImageProviderError("Gemini image is empty or exceeds the size limit.")
    if _sniff_image_mime(data) != mime_type:
        raise ImageProviderError("Gemini image content does not match its declared format.")
    return data


def _extract_image(payload: object) -> tuple[bytes, str]:
    if not isinstance(payload, dict):
        raise ImageProviderError("Gemini returned an invalid response.")
    candidates = payload.get("candidates")
    if not isinstance(candidates, list):
        raise ImageProviderError("Gemini response did not contain an image candidate.")
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content")
        parts = content.get("parts", []) if isinstance(content, dict) else []
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict):
                continue
            inline = part.get("inlineData") or part.get("inline_data")
            if not isinstance(inline, dict):
                continue
            mime_type = inline.get("mimeType") or inline.get("mime_type")
            if inline.get("data"):
                return _decode_image(inline["data"], mime_type), mime_type
    raise ImageProviderError("Gemini response did not contain a generated image.")


def generate_gemini_image(
    settings: Settings,
    prompt: str,
    *,
    aspect_ratio: str,
    image_size: str,
    reference_image: bytes | None = None,
    reference_image_mime: str | None = None,
) -> GeneratedImage:
    """Make one provider request. Callers must own admission, idempotency and durable execution."""
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= 3000:
        raise ValueError("Image prompt must contain 10–3000 characters.")
    if aspect_ratio not in ALLOWED_ASPECT_RATIOS:
        raise ValueError("Unsupported image aspect ratio.")
    if image_size not in ALLOWED_IMAGE_SIZES:
        raise ValueError("Unsupported image size.")
    if reference_image is not None:
        if not reference_image or len(reference_image) > MAX_REFERENCE_IMAGE_BYTES:
            raise ValueError("Reference image must be between 1 byte and 5 MiB.")
        if reference_image_mime not in ALLOWED_IMAGE_MIME_TYPES:
            raise ValueError("Unsupported reference image MIME type.")
        if _sniff_image_mime(reference_image) != reference_image_mime:
            raise ValueError("Reference image content does not match its declared format.")
    elif reference_image_mime is not None:
        raise ValueError("Reference image MIME type requires image data.")

    if not settings.gemini_api_key:
        raise ImageProviderError("Gemini API is not configured on the server.")
    model = settings.gemini_image_model.strip()
    if not model or len(model) > 100 or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-_" for ch in model):
        raise ImageProviderError("Gemini image model configuration is invalid.")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    parts = [{"text": text}]
    if reference_image is not None:
        parts.append({
            "inline_data": {
                "mime_type": reference_image_mime,
                "data": base64.b64encode(reference_image).decode("ascii"),
            }
        })

    try:
        with httpx.Client(timeout=httpx.Timeout(180.0, connect=15.0)) as client:
            response = client.post(
                url,
                headers={
                    "x-goog-api-key": settings.gemini_api_key,
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={
                    "contents": [{"role": "user", "parts": parts}],
                    "generationConfig": {
                        "responseModalities": ["IMAGE"],
                        "imageConfig": {"aspectRatio": aspect_ratio, "imageSize": image_size},
                    },
                },
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        raise ImageProviderError(f"Gemini image request failed with HTTP {exc.response.status_code}.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise ImageProviderError("Gemini image service is temporarily unavailable.") from exc

    content, mime_type = _extract_image(payload)
    return GeneratedImage(content=content, mime_type=mime_type, model=model)
