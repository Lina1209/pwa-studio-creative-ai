import asyncio
import unittest

from app.middleware.upload_body_limit import UploadBodyLimitMiddleware


class UploadBodyLimitMiddlewareTests(unittest.TestCase):
    def run_asgi(self, middleware, scope, messages):
        sent = []
        queue = list(messages)

        async def receive():
            return queue.pop(0) if queue else {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            sent.append(message)

        asyncio.run(middleware(scope, receive, send))
        return sent

    @staticmethod
    async def consume_app(scope, receive, send):
        while True:
            message = await receive()
            if message.get("type") == "http.request" and not message.get("more_body", False):
                break
        await send({"type": "http.response.start", "status": 201, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    def scope(self, headers=None, path="/api/media/upload", method="POST"):
        return {
            "type": "http",
            "method": method,
            "path": path,
            "headers": headers or [],
        }

    def test_rejects_oversized_content_length_before_app_runs(self):
        called = []
        async def app(scope, receive, send):
            called.append(True)
        middleware = UploadBodyLimitMiddleware(app, max_bytes=10)
        sent = self.run_asgi(
            middleware,
            self.scope([(b"content-length", b"11")]),
            [{"type": "http.request", "body": b"", "more_body": False}],
        )
        self.assertEqual(sent[0]["status"], 413)
        self.assertEqual(called, [])

    def test_rejects_chunked_body_when_limit_is_exceeded(self):
        middleware = UploadBodyLimitMiddleware(self.consume_app, max_bytes=10)
        sent = self.run_asgi(
            middleware,
            self.scope(),
            [
                {"type": "http.request", "body": b"123456", "more_body": True},
                {"type": "http.request", "body": b"78901", "more_body": True},
            ],
        )
        self.assertEqual(sent[0]["status"], 413)

    def test_accepts_body_at_exact_limit(self):
        middleware = UploadBodyLimitMiddleware(self.consume_app, max_bytes=10)
        sent = self.run_asgi(
            middleware,
            self.scope(),
            [
                {"type": "http.request", "body": b"12345", "more_body": True},
                {"type": "http.request", "body": b"67890", "more_body": False},
            ],
        )
        self.assertEqual(sent[0]["status"], 201)


    def test_uses_configured_upload_path(self):
        called = []
        async def app(scope, receive, send):
            called.append(scope["path"])
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})
        middleware = UploadBodyLimitMiddleware(app, max_bytes=1, upload_path="/v2/media/upload")
        sent = self.run_asgi(
            middleware,
            self.scope([(b"content-length", b"999")], path="/v2/media/upload"),
            [{"type": "http.request", "body": b"", "more_body": False}],
        )
        self.assertEqual(sent[0]["status"], 413)
        self.assertEqual(called, [])

    def test_does_not_limit_other_routes_or_methods(self):
        called = []
        async def app(scope, receive, send):
            called.append(scope["path"])
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})
        middleware = UploadBodyLimitMiddleware(app, max_bytes=1)
        sent = self.run_asgi(
            middleware,
            self.scope([(b"content-length", b"999")], path="/api/chat"),
            [{"type": "http.request", "body": b"", "more_body": False}],
        )
        self.assertEqual(sent[0]["status"], 200)
        self.assertEqual(called, ["/api/chat"])


if __name__ == "__main__":
    unittest.main()
