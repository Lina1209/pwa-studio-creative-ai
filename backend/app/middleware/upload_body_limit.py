from collections.abc import Awaitable, Callable
from typing import Any

ASGIApp = Callable[[dict[str, Any], Callable[..., Awaitable[dict[str, Any]]], Callable[..., Awaitable[None]]], Awaitable[None]]

# 50 MiB file limit plus a bounded allowance for multipart boundaries and headers.
MAX_UPLOAD_BODY_BYTES = 51 * 1024 * 1024
UPLOAD_PATH = "/api/media/upload"


async def _reject(send: Callable[..., Awaitable[None]]) -> None:
    body = b'{"detail":"Upload request is too large."}'
    await send({
        "type": "http.response.start",
        "status": 413,
        "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"cache-control", b"no-store"),
        ],
    })
    await send({"type": "http.response.body", "body": body})


class UploadBodyLimitMiddleware:
    """Reject oversized upload bodies before multipart parsing/spooling."""

    def __init__(self, app: ASGIApp, max_bytes: int = MAX_UPLOAD_BODY_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: dict[str, Any], receive: Callable[..., Awaitable[dict[str, Any]]], send: Callable[..., Awaitable[None]]) -> None:
        if scope.get("type") != "http" or scope.get("method") != "POST" or scope.get("path") != UPLOAD_PATH:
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
        response_started = False

        async def guarded_receive() -> dict[str, Any]:
            nonlocal received
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise UploadBodyTooLarge()
            return message

        async def tracked_send(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, guarded_receive, tracked_send)
        except UploadBodyTooLarge:
            if not response_started:
                await _reject(send)


class UploadBodyTooLarge(Exception):
    pass
