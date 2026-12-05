"""Gemini 3.1 Flash Image adapter using the supported GenerateContent API."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

import httpx

from app.core.config import Settings


MAX_IMAGE_BYTES = 18 * 1024 * 1024
ALLOWED_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}


class ImageProviderError(RuntimeError):
    pass


class ImageSubmissionUncertainError(ImageProviderError):
    """The image request may have been accepted, but its outcome is unknown."""

    pass


@dataclass(frozen=True)
class GeneratedImage:
    content: bytes
    mime_type: str
    model: str
    usage: dict | None = None


def _decode_image(value: object) -> bytes:
    if not isinstance(value, str) or not value:
        raise ImageProviderError("Gemini response did not include image data.")
    try:
        data = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageProviderError("Gemini returned invalid image data.") from exc
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ImageProviderError("Gemini image is empty or exceeds the size limit.")
    return data


def _extract_image(payload: dict) -> tuple[bytes, str]:
    candidates = payload.get("candidates") or []
    for candidate in candidates:
        content = candidate.get("content") if isinstance(candidate, dict) else None
        for part in (content or {}).get("parts", []) if isinstance(content, dict) else []:
            if not isinstance(part, dict):
                continue
            inline = part.get("inlineData") or part.get("inline_data")
            if isinstance(inline, dict) and inline.get("data"):
                mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                if mime not in ALLOWED_IMAGE_MIME_TYPES:
                    raise ImageProviderError("Gemini returned an unsupported image format.")
                return _decode_image(inline["data"]), mime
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
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= 3000:
        raise ValueError("Image prompt must contain 10–3000 characters.")
    if aspect_ratio not in {"1:1", "3:4", "4:3", "9:16", "16:9"}:
        raise ValueError("Unsupported image aspect ratio.")
    if image_size not in {"1K", "2K"}:
        raise ValueError("Unsupported image size.")
    if reference_image is not None:
        if not reference_image or len(reference_image) > 5 * 1024 * 1024:
            raise ValueError("Reference image must be between 1 byte and 5 MiB.")
        if reference_image_mime not in ALLOWED_IMAGE_MIME_TYPES:
            raise ValueError("Unsupported reference image MIME type.")
    elif reference_image_mime is not None:
        raise ValueError("Reference image MIME type requires image data.")
    if not settings.gemini_api_key:
        raise ImageProviderError("Gemini API is not configured on the server.")

    model = settings.gemini_image_model.strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    parts = []
    if reference_image is not None:
        parts.append({
            "inline_data": {
                "mime_type": reference_image_mime,
                "data": base64.b64encode(reference_image).decode("ascii"),
            }
        })
    parts.append({"text": text})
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
                        "responseModalities": ["TEXT", "IMAGE"],
                        "imageConfig": {"aspectRatio": aspect_ratio, "imageSize": image_size},
                    },
                },
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code >= 500:
            raise ImageSubmissionUncertainError(
                f"Gemini image submission returned HTTP {exc.response.status_code}; acceptance is uncertain."
            ) from exc
        raise ImageProviderError(f"Gemini image request failed with HTTP {exc.response.status_code}.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise ImageSubmissionUncertainError(
            "Gemini image submission outcome is unknown; do not submit it again automatically."
        ) from exc
    try:
        content, mime_type = _extract_image(payload)
    except ImageProviderError as exc:
        # A 2xx response without a usable image may still represent billable work.
        raise ImageSubmissionUncertainError(
            "Gemini accepted the image request but returned no usable image; reconciliation is required."
        ) from exc
    usage = payload.get('usageMetadata') if isinstance(payload.get('usageMetadata'), dict) else None
    return GeneratedImage(content=content, mime_type=mime_type, model=model, usage=usage)
