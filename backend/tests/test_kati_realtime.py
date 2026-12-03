from pathlib import Path
import sys
from types import SimpleNamespace

# Ensure backend/ is importable when pytest is launched from any working directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.services.auth import StudioUser, get_current_user


USER = StudioUser(
    user_id="11111111-1111-4111-8111-111111111111",
    email="creator@example.test",
    role="creator",
)


class FakeResponse:
    def __init__(self, *, content="", payload=None, error=None, headers=None):
        self.text = content
        self._payload = payload
        self._error = error
        self.headers = headers or {}

    def raise_for_status(self):
        if self._error:
            raise self._error

    def json(self):
        return self._payload


class FakeAsyncClient:
    def __init__(self, responses, **kwargs):
        self.responses = responses

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def post(self, *args, **kwargs):
        if not self.responses:
            raise AssertionError("Unexpected outbound POST")
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    async def get(self, *args, **kwargs):
        if not self.responses:
            raise AssertionError("Unexpected outbound GET")
        result = self.responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


@pytest.fixture
def client(monkeypatch):
    test_settings = SimpleNamespace(
        app_name="PWA Studio Test",
        app_env="test",
        api_prefix="/api",
        ai_provider="deepseek",
        deepseek_api_key="test-deepseek-key",
        openai_realtime_enabled=True,
        openai_api_key="server-only-test-key",
        openai_realtime_model="gpt-realtime-2.1-mini",
        openai_realtime_voice="marin",
        kati_realtime_hourly_limit=3,
        kati_realtime_daily_limit=10,
        supabase_url="https://supabase.example.test",
        supabase_service_role_key="test-service-role",
        allowed_origins=["https://ui.example.test"],
    )
    monkeypatch.setattr(main, "settings", test_settings)
    monkeypatch.setattr(main, "ensure_user_not_suspended", lambda *args: None)
    main.app.dependency_overrides[get_current_user] = lambda: USER
    with TestClient(main.app) as test_client:
        yield test_client
    main.app.dependency_overrides.clear()


def install_outbound_responses(monkeypatch, responses):
    monkeypatch.setattr(
        main.httpx,
        "AsyncClient",
        lambda **kwargs: FakeAsyncClient(responses, **kwargs),
    )


def test_capabilities_disabled_is_consistent(client, monkeypatch):
    main.settings.openai_realtime_enabled = False

    response = client.get("/api/voice/capabilities")

    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert body["realtime_enabled"] is False
    assert body["mode"] == "browser_fallback"


def test_realtime_rejects_wrong_content_type_before_quota(client, monkeypatch):
    install_outbound_responses(monkeypatch, [])

    response = client.post(
        "/api/voice/realtime-session",
        content="offer",
        headers={"Content-Type": "text/plain"},
    )

    assert response.status_code == 415


def test_realtime_rejects_empty_offer_before_quota(client, monkeypatch):
    install_outbound_responses(monkeypatch, [])

    response = client.post(
        "/api/voice/realtime-session",
        content=b"",
        headers={"Content-Type": "application/sdp"},
    )

    assert response.status_code == 400


def test_realtime_returns_429_when_quota_is_exhausted(client, monkeypatch):
    install_outbound_responses(monkeypatch, [FakeResponse(payload=False)])

    response = client.post(
        "/api/voice/realtime-session",
        content="v=0\r\n",
        headers={"Content-Type": "application/sdp"},
    )

    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "realtime_voice_rate_limited"


def test_realtime_fails_closed_when_quota_store_is_unavailable(client, monkeypatch):
    install_outbound_responses(
        monkeypatch,
        [httpx.ConnectError("quota store unavailable")],
    )

    response = client.post(
        "/api/voice/realtime-session",
        content="v=0\r\n",
        headers={"Content-Type": "application/sdp"},
    )

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "realtime_quota_unavailable"


def test_realtime_provider_failure_is_sanitized(client, monkeypatch):
    install_outbound_responses(
        monkeypatch,
        [
            FakeResponse(payload=True),
            httpx.ConnectError("provider failure with secret details"),
        ],
    )

    response = client.post(
        "/api/voice/realtime-session",
        content="v=0\r\n",
        headers={"Content-Type": "application/sdp"},
    )

    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "realtime_provider_unavailable"
    assert "secret" not in response.text
    assert "server-only-test-key" not in response.text


def test_realtime_success_returns_sdp_without_cache(client, monkeypatch):
    install_outbound_responses(
        monkeypatch,
        [
            FakeResponse(payload=True),
            FakeResponse(content="v=0\r\no=test-answer\r\n", headers={"Location": "https://api.openai.com/v1/realtime/calls/call_test123"}),
            FakeResponse(),
        ],
    )

    response = client.post(
        "/api/voice/realtime-session",
        content="v=0\r\no=test-offer\r\n",
        headers={"Content-Type": "application/sdp"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/sdp")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-kati-session-id"]
    assert "server-only-test-key" not in response.text


def test_realtime_rejects_untrusted_provider_location(client, monkeypatch):
    install_outbound_responses(
        monkeypatch,
        [
            FakeResponse(payload=True),
            FakeResponse(content="v=0\\r\\no=test-answer\\r\\n", headers={"Location": "https://attacker.example/v1/realtime/calls/call_test123"}),
        ],
    )

    response = client.post(
        "/api/voice/realtime-session",
        content="v=0\\r\\n",
        headers={"Content-Type": "application/sdp"},
    )

    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "realtime_session_tracking_unavailable"


def test_realtime_empty_provider_answer_is_rejected(client, monkeypatch):
    install_outbound_responses(
        monkeypatch,
        [
            FakeResponse(payload=True),
            FakeResponse(content=""),
        ],
    )

    response = client.post(
        "/api/voice/realtime-session",
        content="v=0\r\n",
        headers={"Content-Type": "application/sdp"},
    )

    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "realtime_provider_unavailable"
