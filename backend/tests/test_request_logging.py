import logging
import re

from fastapi.testclient import TestClient

from app.main import app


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
