"""Server-side Kling 4.0 Omni adapter.

Not wired to a user route or worker yet. Safe by default: disabled unless
explicitly enabled, requires a server-only API key, never logs credentials,
and accepts only HTTPS references supplied by a future trusted media bridge.
"""
from __future__ import annotations

import base64
import re

import httpx
from fastapi import HTTPException

from app.core.config import Settings

_TASK_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_ALLOWED_RESOLUTIONS = {"720p", "1080p", "4k"}
_ALLOWED_RATIOS = {"16:9", "9:16", "1:1", "4:3", "3:4", "21:9", "adaptive"}


class Kling4OmniProvider:
    provider_name = "kling"

    def __init__(self, settings: Settings, *, client: httpx.Client | None = None):
        self.settings = settings
        self._client = client

    def capabilities(self) -> dict:
        return {
            "model": "kling-4.0",
            "mode": "omni-reference",
            "max_duration_seconds": 30,
            "max_reference_images": 10,
            "max_total_reference_assets": 15,
            "resolutions": ["720p", "1080p", "4k"],
            "dynamic_ranges": ["sdr", "hdr"],
            "provider_submission_enabled": bool(
                self.settings.kling_video_enabled and self.settings.kling_api_key
            ),
        }

    @staticmethod
    def _validate_reference_base64(value: str) -> str:
        if not isinstance(value, str) or not value or len(value) > 40 * 1024 * 1024:
            raise HTTPException(status_code=422, detail="Kling reference image data is missing or too large.")
        try:
            decoded = base64.b64decode(value, validate=True)
        except (ValueError, TypeError) as exc:
            raise HTTPException(status_code=422, detail="Kling reference image data is invalid.") from exc
        if not decoded or len(decoded) > 30 * 1024 * 1024:
            raise HTTPException(status_code=422, detail="Kling reference images must be no larger than 30 MB.")
        return value


    def _request(self, method: str, path: str, *, payload: dict | None = None, params: dict | None = None):
        if not self.settings.kling_video_enabled:
            raise HTTPException(status_code=503, detail="Kling video generation is disabled by the studio owner.")
        if not self.settings.kling_api_key:
            raise HTTPException(status_code=503, detail="Kling API credentials are not configured.")
        base = self.settings.kling_api_base_url.rstrip("/")
        if not base.startswith("https://"):
            raise HTTPException(status_code=503, detail="Kling API endpoint must use HTTPS.")
        headers = {
            "Authorization": f"Bearer {self.settings.kling_api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            if self._client is not None:
                response = self._client.request(
                    method, f"{base}{path}", headers=headers, json=payload, params=params
                )
            else:
                with httpx.Client(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
                    response = client.request(
                        method, f"{base}{path}", headers=headers, json=payload, params=params
                    )
            response.raise_for_status()
            body = response.json()
        except httpx.TimeoutException as exc:
            # A timeout after POST may mean Kling accepted the task. Never retry here.
            raise HTTPException(
                status_code=503,
                detail="Kling submission outcome is uncertain; reconcile before retrying.",
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise HTTPException(status_code=502, detail="Kling rejected or could not process the request.") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(status_code=502, detail="Kling returned an invalid response.") from exc
        if not isinstance(body, dict) or body.get("code") != 0 or not isinstance(body.get("data"), (dict, list)):
            raise HTTPException(status_code=502, detail="Kling returned an invalid task response.")
        return body["data"]

    def build_payload(self, request: dict, *, idempotency_key: str) -> dict:
        prompt = request.get("prompt")
        duration = request.get("duration_seconds", 10)
        resolution = request.get("resolution", "1080p")
        ratio = request.get("aspect_ratio", "16:9")
        if not isinstance(prompt, str) or not prompt.strip():
            raise HTTPException(status_code=422, detail="A bounded video prompt is required.")
        english_chars = sum(1 for char in prompt if ord(char) < 128)
        other_chars = len(prompt) - english_chars
        if english_chars / 26000 + other_chars / 11000 > 1:
            raise HTTPException(status_code=422, detail="The video prompt exceeds Kling's language-specific limit.")
        if type(duration) is not int or not 3 <= duration <= 30:
            raise HTTPException(status_code=422, detail="Kling duration must be between 3 and 30 seconds.")
        if resolution not in _ALLOWED_RESOLUTIONS or ratio not in _ALLOWED_RATIOS:
            raise HTTPException(status_code=422, detail="Unsupported Kling video output settings.")
        if not isinstance(idempotency_key, str) or not _TASK_ID_RE.fullmatch(idempotency_key):
            raise HTTPException(status_code=422, detail="A valid idempotency key is required.")

        contents = [{"type": "prompt", "text": prompt.strip()}]
        references = request.get("reference_images", [])
        if not isinstance(references, list) or len(references) > 10:
            raise HTTPException(status_code=422, detail="Kling accepts at most 10 image references.")
        for index, reference in enumerate(references, start=1):
            if not isinstance(reference, dict) or reference.get("mime_type") not in {"image/jpeg", "image/png"}:
                raise HTTPException(status_code=422, detail="Kling references must be validated JPEG or PNG assets.")
            contents.append({
                "type": "refer_image",
                "url": self._validate_reference_base64(reference.get("base64")),
                "id": f"image_{index}",
            })
        settings = {"duration": duration, "resolution": resolution, "aspect_ratio": ratio}
        dynamic_range = request.get("dynamic_range", "sdr")
        if dynamic_range not in {"sdr", "hdr"} or (dynamic_range == "hdr" and resolution == "720p"):
            raise HTTPException(status_code=422, detail="HDR requires 1080p or 4K output.")
        settings["dynamic_range"] = dynamic_range
        return {
            "contents": contents,
            "settings": settings,
            "options": {"external_task_id": idempotency_key, "watermark_info": {"enabled": False}},
        }

    def submit(self, request: dict, *, idempotency_key: str) -> dict:
        payload = self.build_payload(request, idempotency_key=idempotency_key)
        data = self._request("POST", "/omni-video/kling-4.0", payload=payload)
        task_id = data.get("id") if isinstance(data, dict) else None
        status = data.get("status") if isinstance(data, dict) else None
        if not isinstance(task_id, str) or not task_id or status not in {
            "submitted", "processing", "succeeded", "failed"
        }:
            raise HTTPException(status_code=502, detail="Kling returned an incomplete task receipt.")
        return {"provider": self.provider_name, "provider_job_id": task_id, "status": status}


    def get_status_by_external_task_id(self, external_task_id: str) -> dict | None:
        """Reconcile a submission timeout by its stable external task ID before retrying POST."""
        if not isinstance(external_task_id, str) or not _TASK_ID_RE.fullmatch(external_task_id):
            raise HTTPException(status_code=422, detail="Invalid Kling external task identifier.")
        data = self._request("GET", "/tasks", params={"external_task_ids": external_task_id})
        if not isinstance(data, list):
            raise HTTPException(status_code=502, detail="Kling returned an invalid task query response.")
        matches = [
            item for item in data
            if isinstance(item, dict) and item.get("external_id") == external_task_id
        ]
        if not matches:
            return None
        if len(matches) != 1:
            raise HTTPException(status_code=409, detail="Kling returned duplicate external task matches.")
        task = matches[0]
        status = task.get("status")
        if status not in {"submitted", "processing", "succeeded", "failed"}:
            raise HTTPException(status_code=502, detail="Kling returned an unknown task state.")
        outputs = task.get("outputs") if isinstance(task.get("outputs"), list) else []
        video = next((item for item in outputs if isinstance(item, dict) and item.get("type") == "video"), None)
        return {
            "provider": self.provider_name,
            "provider_job_id": task.get("id"),
            "status": status,
            "video_url": video.get("url") if video else None,
            "duration_seconds": video.get("duration") if video else None,
            "usage": task.get("usage") if isinstance(task.get("usage"), dict) else None,
            "failure_message": task.get("message") if status == "failed" else None,
        }

    def get_status(self, provider_job_id: str) -> dict:
        if not isinstance(provider_job_id, str) or not _TASK_ID_RE.fullmatch(provider_job_id):
            raise HTTPException(status_code=422, detail="Invalid Kling task identifier.")
        data = self._request("GET", "/tasks", params={"task_ids": provider_job_id})
        if not isinstance(data, list):
            raise HTTPException(status_code=502, detail="Kling returned an invalid task query response.")
        matches = [item for item in data if isinstance(item, dict) and item.get("id") == provider_job_id]
        if len(matches) != 1:
            raise HTTPException(status_code=404, detail="Kling task was not found.")
        task = matches[0]
        status = task.get("status")
        if status not in {"submitted", "processing", "succeeded", "failed"}:
            raise HTTPException(status_code=502, detail="Kling returned an unknown task state.")
        outputs = task.get("outputs") if isinstance(task.get("outputs"), list) else []
        video = next((item for item in outputs if isinstance(item, dict) and item.get("type") == "video"), None)
        return {
            "provider": self.provider_name,
            "provider_job_id": provider_job_id,
            "status": status,
            "video_url": video.get("url") if video else None,
            "duration_seconds": video.get("duration") if video else None,
            "usage": task.get("usage") if isinstance(task.get("usage"), dict) else None,
            "failure_message": task.get("message") if status == "failed" else None,
        }
