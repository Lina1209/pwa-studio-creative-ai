from collections.abc import Awaitable, Callable
from typing import Any

ASGIApp = Callable[[dict[str, Any], Callable[..., Awaitable[dict[str, Any]]], Callable[..., Awaitable[None]]], Awaitable[None]]

# 50 MiB file limit plus bounded multipart overhead.
MAX_UPLOAD_BODY_BYTES = 51 * 1024 * 1024
UPLOAD_PATH = "/api/media/upload"
_TOO_LARGE_BODY = b'{"detail":"Upload request is too large."}'


async def _reject(send: Callable[..., Awaitable[None]]) -> None:
    await send({
        "type": "http.response.start",
        "status": 413,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(_TOO_LARGE_BODY)).encode("ascii")),
            (b"cache-control", b"no-store"),
        ],
    })
    await send({"type": "http.response.body", "body": _TOO_LARGE_BODY})


class UploadBodyLimitMiddleware:
    """Bound upload request bodies before multipart parsing/spooling."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_UPLOAD_BODY_BYTES, upload_path: str = UPLOAD_PATH):
        self.app = app
        self.max_bytes = max_bytes
        self.upload_path = upload_path

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Awaitable[dict[str, Any]]], send: Callable[..., Awaitable[None]]) -> None:
        if scope.get("type") != "http" or scope.get("method") != "POST" or scope.get("path") != self.upload_path:
            await self.app(scope, receive, send)
            return

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        raw_length = headers.get(b"content-length")
        if raw_length is not None:
            try:
                declared_length = int(raw_length)
            except (TypeError, ValueError):
                await _reject(send)
                return
            if declared_length < 0 or declared_length > self.max_bytes:
                await _reject(send)
                return

        received = 0
        overflowed = False
        buffered_response: list[dict[str, Any]] = []

        async def guarded_receive() -> dict[str, Any]:
            nonlocal received, overflowed
            if overflowed:
                return {"type": "http.request", "body": b"", "more_body": False}
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    overflowed = True
                    # End the stream cleanly; response is replaced with 413 below.
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def buffered_send(message: dict[str, Any]) -> None:
            # The upload endpoint returns a small JSON response. Buffering its
            # response lets us replace parser errors caused by truncation with
            # a deterministic 413, without sending conflicting ASGI responses.
            buffered_response.append(message)

        try:
            await self.app(scope, guarded_receive, buffered_send)
        except Exception:
            if not overflowed:
                raise

        if overflowed:
            await _reject(send)
            return

        for message in buffered_response:
            await send(message)


class UploadBodyTooLarge(Exception):
    """Compatibility exception retained for callers/tests."""
    pass
