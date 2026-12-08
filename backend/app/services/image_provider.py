from __future__ import annotations
import base64, binascii
from dataclasses import dataclass
import httpx
from app.core.config import Settings

MAX_IMAGE_BYTES = 18 * 1024 * 1024
ALLOWED_IMAGE_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}

class ImageProviderError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code

@dataclass(frozen=True)
class GeneratedImage:
    content: bytes
    mime_type: str
    model: str

def _extract(payload: dict):
    for candidate in payload.get("candidates") or []:
        content = candidate.get("content") if isinstance(candidate, dict) else None
        for part in content.get("parts", []) if isinstance(content, dict) else []:
            inline = (part.get("inlineData") or part.get("inline_data")) if isinstance(part, dict) else None
            if isinstance(inline, dict) and inline.get("data"):
                mime = inline.get("mimeType") or inline.get("mime_type") or "image/png"
                if mime not in ALLOWED_IMAGE_MIME_TYPES:
                    raise ImageProviderError("Unsupported image MIME type.")
                try:
                    data = base64.b64decode(inline["data"], validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise ImageProviderError("Gemini returned invalid image data.") from exc
                if not data or len(data) > MAX_IMAGE_BYTES:
                    raise ImageProviderError("Gemini image is empty or too large.")
                return data, mime
    raise ImageProviderError("Gemini response did not contain an image.")

def generate_gemini_image(settings: Settings, prompt: str, *, aspect_ratio: str, image_size: str,
                          reference_image: bytes | None = None, reference_image_mime: str | None = None):
    if not settings.gemini_api_key:
        raise ImageProviderError("Gemini API is not configured.")
    if not 10 <= len(prompt.strip()) <= 3000:
        raise ValueError("Prompt must contain 10–3000 characters.")
    if aspect_ratio not in {"1:1", "3:4", "4:3", "9:16", "16:9"} or image_size not in {"1K", "2K"}:
        raise ValueError("Unsupported image settings.")
    if reference_image is not None and (not reference_image or len(reference_image) > 5 * 1024 * 1024
                                        or reference_image_mime not in ALLOWED_IMAGE_MIME_TYPES):
        raise ValueError("Invalid reference image.")
    model = settings.gemini_image_model.strip()
    parts = []
    if reference_image is not None:
        parts.append({"inline_data": {"mime_type": reference_image_mime,
                                      "data": base64.b64encode(reference_image).decode("ascii")}})
    parts.append({"text": prompt.strip()})
    try:
        with httpx.Client(timeout=httpx.Timeout(180.0, connect=15.0)) as client:
            response = client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"},
                json={"contents": [{"role": "user", "parts": parts}],
                      "generationConfig": {"responseModalities": ["TEXT", "IMAGE"],
                                           "imageConfig": {"aspectRatio": aspect_ratio, "imageSize": image_size}}},
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        # Preserve a safe status category for the API layer without leaking
        # provider response bodies, request IDs, or credentials.
        raise ImageProviderError("Gemini provider rejected or could not process the request.",
                                 status_code=exc.response.status_code) from exc
    except httpx.HTTPError as exc:
        raise ImageProviderError("Gemini is temporarily unavailable.", status_code=503) from exc
    except ValueError as exc:
        raise ImageProviderError("Gemini returned an invalid response.", status_code=502) from exc
    data, mime = _extract(payload)
    return GeneratedImage(data, mime, model)
