import asyncio
import logging
import re
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app, request_logging_middleware


def test_api_response_has_request_id_and_logs_route_template(caplog):
    with caplog.at_level(logging.INFO, logger="app.main"):
        response = TestClient(app).get("/api/health")

    request_id = response.headers.get("x-request-id")
    assert request_id is not None
    assert re.fullmatch(r"[0-9a-f]{32}", request_id)
    assert f"request_id={request_id}" in caplog.text
    assert "method=GET" in caplog.text
    assert "route=/api/health" in caplog.text
    assert "status_code=200" in caplog.text


def test_unmatched_route_logging_does_not_include_query_values(caplog):
    secret_marker = "do-not-log-this-query-value"
    with caplog.at_level(logging.INFO, logger="app.main"):
        response = TestClient(app).get(f"/api/not-a-real-route?token={secret_marker}")

    assert response.status_code == 404
    assert response.headers.get("x-request-id")
    assert secret_marker not in caplog.text
    assert "http_request_completed" in caplog.text


def test_unhandled_exception_returns_safe_request_id_without_logging_exception_text(caplog):
    secret_marker = "private-provider-error-payload"
    request = SimpleNamespace(
        scope={"route": SimpleNamespace(path="/api/test-error")},
        method="GET",
    )

    async def failing_call(_request):
        raise RuntimeError(secret_marker)

    async def run():
        return await request_logging_middleware(request, failing_call)

    with caplog.at_level(logging.ERROR, logger="app.main"):
        response = asyncio.run(run())

    assert response.status_code == 500
    assert response.headers.get("X-Request-ID")
    assert secret_marker not in response.body.decode()
    assert secret_marker not in caplog.text
    assert "error_type=RuntimeError" in caplog.text


def test_browser_can_read_request_id_header():
    response = TestClient(app).get(
        "/api/health",
        headers={"Origin": "https://lina1209.github.io"},
    )
    assert "x-request-id" in response.headers.get("access-control-expose-headers", "").lower()


def test_unhandled_server_error_keeps_cors_and_request_id():
    path = "/__test/request-id-cors-error"
    origin = "https://lina1209.github.io"

    def fail_without_safe_details():
        raise RuntimeError("private exception payload")

    app.add_api_route(path, fail_without_safe_details, methods=["GET"])
    try:
        response = TestClient(app, raise_server_exceptions=False).get(
            path,
            headers={"Origin": origin},
        )
    finally:
        app.router.routes[:] = [
            route for route in app.router.routes
            if getattr(route, "path", None) != path
        ]

    assert response.status_code == 500
    assert response.headers.get("access-control-allow-origin") == origin
    assert "x-request-id" in response.headers.get("access-control-expose-headers", "").lower()
    assert response.headers.get("x-request-id")
    assert "private exception payload" not in response.text
