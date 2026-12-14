"""Server-side Kling 4.0 Omni adapter.

This adapter is deliberately not wired to a user route or worker yet. It is
safe-by-default: disabled unless explicitly enabled, requires a server-only
API key, never logs credentials, and accepts only HTTPS reference URLs created
by a future trusted private-media transfer service.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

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
    def _validate_reference_url(value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise HTTPException(status_code=422, detail="Kling reference assets must use trusted HTTPS URLs.")
        if len(value) > 4096:
            raise HTTPException(status_code=422, detail="Kling reference URL is too long.")
        return value

    def _request(self, method: str, path: str, *, payload: dict | None = None) -> dict:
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
                response = self._client.request(method, f"{base}{path}", headers=headers, json=payload)
            else:
                with httpx.Client(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
                    response = client.request(method, f"{base}{path}", headers=headers, json=payload)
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
        if not isinstance(body, dict) or body.get("code") != 0 or not isinstance(body.get("data"), dict):
            raise HTTPException(status_code=502, detail="Kling returned an invalid task response.")
        return body["data"]

    def build_payload(self, request: dict, *, idempotency_key: str) -> dict:
        prompt = request.get("prompt")
        duration = request.get("duration_seconds", 10)
        resolution = request.get("resolution", "1080p")
        ratio = request.get("aspect_ratio", "16:9")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 26000:
            raise HTTPException(status_code=422, detail="A bounded video prompt is required.")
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
            if not isinstance(reference, dict):
                raise HTTPException(status_code=422, detail="Invalid Kling reference asset.")
            ref_id = f"image_{index}"
            contents.append({
                "type": "refer_image",
                "url": self._validate_reference_url(str(reference.get("url", ""))),
                "id": ref_id,
            })
        # References are deliberately not silently attached to prompts: the
        # future scene planner must describe each reference's intended role.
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
        task_id = data.get("id")
        status = data.get("status")
        if not isinstance(task_id, str) or not task_id or status not in {
            "submitted", "processing", "succeeded", "failed"
        }:
            raise HTTPException(status_code=502, detail="Kling returned an incomplete task receipt.")
        return {"provider": self.provider_name, "provider_job_id": task_id, "status": status}

    def get_status(self, provider_job_id: str) -> dict:
        # The official single-task query path is not yet pinned in this adapter.
        # Do not guess an endpoint or accidentally create a second paid task.
        if not isinstance(provider_job_id, str) or not _TASK_ID_RE.fullmatch(provider_job_id):
            raise HTTPException(status_code=422, detail="Invalid Kling task identifier.")
        raise HTTPException(
            status_code=501,
            detail="Kling task polling is not enabled until its single-task query contract is verified.",
        )
