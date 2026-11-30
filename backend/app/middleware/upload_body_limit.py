from collections.abc import Awaitable, Callable
from typing import Any

ASGIApp = Callable[[dict[str, Any], Callable[..., Awaitable[dict[str, Any]]], Callable[..., Awaitable[None]]], Awaitable[None]]

# 50 MiB file limit plus a bounded allowance for multipart boundaries and headers.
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
        overflowed = False
        response_started = False
        replacement_body_sent = False

        async def guarded_receive() -> dict[str, Any]:
            nonlocal received, overflowed
            if overflowed:
                return {"type": "http.request", "body": b"", "more_body": False}
            message = await receive()
            if message.get("type") == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    overflowed = True
                    # Terminate the body stream cleanly. Some multipart parsers
                    # translate arbitrary receive exceptions into HTTP 400;
                    # tracked_send below normalizes this specific case to 413.
                    return {"type": "http.request", "body": b"", "more_body": False}
            return message

        async def tracked_send(message: dict[str, Any]) -> None:
            nonlocal response_started, replacement_body_sent
            if overflowed:
                if message.get("type") == "http.response.start":
                    response_started = True
                    await send({
                        "type": "http.response.start",
                        "status": 413,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(_TOO_LARGE_BODY)).encode("ascii")),
                            (b"cache-control", b"no-store"),
                        ],
                    })
                    return
                if message.get("type") == "http.response.body":
                    if not replacement_body_sent:
                        replacement_body_sent = True
                        await send({
                            "type": "http.response.body",
                            "body": _TOO_LARGE_BODY,
                            "more_body": False,
                        })
                    return
            if message.get("type") == "http.response.start":
                response_started = True
            await send(message)

        await self.app(scope, guarded_receive, tracked_send)


class UploadBodyTooLarge(Exception):
    """Backward-compatible exception name; overflow is now normalized to HTTP 413."""
    pass
