"""Gemini Omni Flash asynchronous video generation adapter."""
from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

import httpx

from app.core.config import Settings


MAX_VIDEO_BYTES = 60 * 1024 * 1024


class VideoProviderError(RuntimeError):
    pass


class VideoSubmissionUncertainError(VideoProviderError):
    """The submit may have reached the provider, but no usable response was received."""

    pass


@dataclass(frozen=True)
class VideoOperation:
    interaction_id: str
    status: str


@dataclass(frozen=True)
class GeneratedVideo:
    content: bytes
    mime_type: str


def start_gemini_video(settings: Settings, prompt: str, *, aspect_ratio: str, duration_seconds: int,
                      reference_image: bytes | None = None, reference_image_mime: str | None = None) -> VideoOperation:
    text = prompt.strip() if isinstance(prompt, str) else ""
    if not 10 <= len(text) <= 3000:
        raise ValueError("Video prompt must contain 10–3000 characters.")
    if aspect_ratio not in {"16:9", "9:16"} or duration_seconds not in {5, 8, 10}:
        raise ValueError("Unsupported video configuration.")
    if reference_image is not None:
        if not reference_image or len(reference_image) > 5 * 1024 * 1024:
            raise ValueError("Reference image must be between 1 byte and 5 MiB.")
        if reference_image_mime not in {"image/png", "image/jpeg", "image/webp"}:
            raise ValueError("Unsupported reference image MIME type.")
    elif reference_image_mime is not None:
        raise ValueError("Reference image MIME type requires image data.")
    if not settings.gemini_api_key:
        raise VideoProviderError("Gemini API is not configured on the server.")
    url = "https://generativelanguage.googleapis.com/v1beta/interactions"
    input_blocks = [{"type": "text", "text": text}]
    task = "text_to_video"
    if reference_image is not None:
        input_blocks.append({
            "type": "image",
            "mime_type": reference_image_mime,
            "data": base64.b64encode(reference_image).decode("ascii"),
        })
        task = "image_to_video"
    try:
        with httpx.Client(timeout=httpx.Timeout(60.0, connect=15.0)) as client:
            response = client.post(
                url,
                headers={
                    "x-goog-api-key": settings.gemini_api_key,
                    "Api-Revision": "2026-05-20",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                json={
                    "model": settings.gemini_video_model.strip(),
                    "background": True,
                    "store": True,
                    "input": input_blocks,
                    "response_format": {
                        "type": "video", "delivery": "inline",
                        "aspect_ratio": aspect_ratio, "resolution": "720p",
                        "duration": f"{duration_seconds}s",
                    },
                    "generation_config": {"video_config": {"task": task}},
                },
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code >= 500:
            raise VideoSubmissionUncertainError(
                f"Gemini video submission returned HTTP {exc.response.status_code}; acceptance is uncertain."
            ) from exc
        raise VideoProviderError(f"Gemini video request failed with HTTP {exc.response.status_code}.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        # Timeouts, connection resets after send, and malformed 2xx responses do
        # not prove that the provider rejected the paid submission.
        raise VideoSubmissionUncertainError(
            "Gemini video submission outcome is unknown; do not submit it again automatically."
        ) from exc
    interaction_id = payload.get("id")
    status = payload.get("status") or "in_progress"
    if not isinstance(interaction_id, str) or not interaction_id:
        raise VideoSubmissionUncertainError(
            "Gemini returned a successful response without a usable interaction ID."
        )
    return VideoOperation(interaction_id=interaction_id, status=status)


def get_gemini_video_operation(settings: Settings, interaction_id: str) -> dict:
    if not settings.gemini_api_key:
        raise VideoProviderError("Gemini API is not configured on the server.")
    if not interaction_id or len(interaction_id) > 300:
        raise ValueError("Invalid video interaction ID.")
    url = "https://generativelanguage.googleapis.com/v1beta/interactions/" + interaction_id
    try:
        with httpx.Client(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
            response = client.get(
                url,
                headers={
                    "x-goog-api-key": settings.gemini_api_key,
                    "Api-Revision": "2026-05-20",
                    "Accept": "application/json",
                },
            )
            response.raise_for_status()
            return response.json()
    except httpx.HTTPStatusError as exc:
        raise VideoProviderError(f"Gemini video status request failed with HTTP {exc.response.status_code}.") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise VideoProviderError("Gemini video status is temporarily unavailable.") from exc


def extract_gemini_video(payload: dict) -> GeneratedVideo:
    for step in payload.get("steps") or []:
        if not isinstance(step, dict) or step.get("type") != "model_output":
            continue
        for block in step.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "video" and block.get("data"):
                encoded = block["data"]
                mime = block.get("mime_type") or "video/mp4"
                if mime != "video/mp4" or not isinstance(encoded, str):
                    raise VideoProviderError("Gemini returned an unsupported video format.")
                try:
                    data = base64.b64decode(encoded, validate=True)
                except (binascii.Error, ValueError) as exc:
                    raise VideoProviderError("Gemini returned invalid video data.") from exc
                if not data or len(data) > MAX_VIDEO_BYTES:
                    raise VideoProviderError("Gemini video is empty or exceeds the size limit.")
                return GeneratedVideo(content=data, mime_type=mime)
    output = payload.get("output_video")
    if isinstance(output, dict) and output.get("data"):
        encoded = output["data"]
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise VideoProviderError("Gemini returned invalid video data.") from exc
        mime = output.get("mime_type") or "video/mp4"
        if mime == "video/mp4" and data and len(data) <= MAX_VIDEO_BYTES:
            return GeneratedVideo(content=data, mime_type=mime)
    raise VideoProviderError("Gemini completed without an inline video file.")
