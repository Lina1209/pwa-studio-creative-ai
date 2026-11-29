"""Google Gemini Nano Banana image generation adapter."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

import httpx

from app.core.config import Settings


MAX_IMAGE_BYTES = 18 * 1024 * 1024


class ImageProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class GeneratedImage:
    content: bytes
    mime_type: str
    model: str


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
    for step in payload.get("steps") or []:
        if not isinstance(step, dict):
            continue
        for block in step.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "image" and block.get("data"):
                mime = block.get("mime_type") or "image/png"
                if mime not in {"image/png", "image/jpeg", "image/webp"}:
                    raise ImageProviderError("Gemini returned an unsupported image format.")
                return _decode_image(block["data"]), mime
    output = payload.get("output_image")
    if isinstance(output, dict) and output.get("data"):
        mime = output.get("mime_type") or "image/png"
        if mime not in {"image/png", "image/jpeg", "image/webp"}:
            raise ImageProviderError("Gemini returned an unsupported image format.")
        return _decode_image(output["data"]), mime
    raise ImageProviderError("Gemini response did not contain a completed image block.")


def generate_gemini_image(settings: Settings, prompt: str, *, aspect_ratio: str, image_size: str) -> GeneratedImage:
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= 3000:
        raise ValueError("Image prompt must contain 10–3000 characters.")
    if aspect_ratio not in {"1:1", "3:4", "4:3", "9:16", "16:9"}:
        raise ValueError("Unsupported image aspect ratio.")
    if image_size not in {"1K", "2K"}:
        raise ValueError("Unsupported image size.")
    if not settings.gemini_api_key:
        raise ImageProviderError("Gemini API is not configured on the server.")
    model = settings.gemini_image_model.strip()
    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    try:
        with httpx.Client(timeout=httpx.Timeout(180.0, connect=15.0)) as client:
            response = client.post(
                url,
                headers={
                    "x-goog-api-key": settings.gemini_api_key,
                    "Api-Revision": "2026-05-20",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={
                    "model": model,
                    "input": text,
                    "response_format": {
                        "type": "image",
                        "mime_type": "image/png",
                        "aspect_ratio": aspect_ratio,
                        "image_size": image_size,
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
