import asyncio
import unittest

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import JSONResponse

from app.middleware.upload_body_limit import UploadBodyLimitMiddleware


class UploadBodyLimitIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.endpoint_called = False
        app = FastAPI()

        @app.post("/api/media/upload")
        async def upload(file: UploadFile = File(...)):
            self.endpoint_called = True
            return JSONResponse({"filename": file.filename})

        app.add_middleware(UploadBodyLimitMiddleware, max_bytes=16)
        self.app = app

    def run_asgi(self, *, headers, chunks):
        sent = []
        queue = list(chunks)

        async def receive():
            if queue:
                return queue.pop(0)
            return {"type": "http.disconnect"}

        async def send(message):
            sent.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/media/upload",
            "raw_path": b"/api/media/upload",
            "query_string": b"",
            "root_path": "",
            "headers": headers,
            "client": ("127.0.0.1", 12345),
            "server": ("testserver", 80),
        }
        asyncio.run(self.app(scope, receive, send))
        starts = [m for m in sent if m["type"] == "http.response.start"]
        bodies = [m.get("body", b"") for m in sent if m["type"] == "http.response.body"]
        return starts, b"".join(bodies)

    def test_content_length_rejected_before_multipart_endpoint(self):
        starts, body = self.run_asgi(
            headers=[
                (b"content-type", b"multipart/form-data; boundary=x"),
                (b"content-length", b"17"),
            ],
            chunks=[{"type": "http.request", "body": b"", "more_body": False}],
        )
        self.assertEqual(starts[0]["status"], 413)
        self.assertFalse(self.endpoint_called)
        self.assertIn(b"too large", body.lower())

    def test_chunked_multipart_over_limit_returns_413(self):
        boundary = b"x"
        prefix = (
            b"--x\r\n"
            b'Content-Disposition: form-data; name="file"; filename="a.txt"\r\n'
            b"Content-Type: text/plain\r\n\r\n"
        )
        payload = prefix + (b"a" * 32) + b"\r\n--x--\r\n"
        starts, body = self.run_asgi(
            headers=[(b"content-type", b"multipart/form-data; boundary=x")],
            chunks=[
                {"type": "http.request", "body": payload[:12], "more_body": True},
                {"type": "http.request", "body": payload[12:], "more_body": False},
            ],
        )
        self.assertTrue(starts)
        self.assertEqual(starts[0]["status"], 413)
        self.assertFalse(self.endpoint_called)
        self.assertIn(b"too large", body.lower())


if __name__ == "__main__":
    unittest.main()
