from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services.auth import StudioUser, get_current_user
from app.services.ai_admission_contract import AdmissionDecision, AdmissionRejected, AdmissionStatus


USER_ID = "22222222-2222-4222-8222-222222222222"


class AdmittingAdapter:
    def __init__(self, decision):
        self.decision = decision
        self.calls = []

    def reserve(self, request):
        self.calls.append(request)
        return self.decision


def _client(monkeypatch, *, enabled, adapter, provider_calls):
    # Patch the globals dictionary used by the actual registered endpoint functions.
    endpoint = next(route.endpoint for route in app.routes if getattr(route, "path", None) == "/api/chat")
    endpoint_globals = endpoint.__globals__
    monkeypatch.setitem(endpoint_globals, "settings", Settings(ai_admission_enforcement_enabled=enabled))
    monkeypatch.setitem(endpoint_globals, "ai_admission_adapter", adapter)
    monkeypatch.setitem(endpoint_globals, "ask_ai", lambda *args, **kwargs: provider_calls.append("provider"))
    # These route tests isolate admission behavior; suspension lookup is covered elsewhere.
    monkeypatch.setitem(endpoint_globals, "ensure_user_not_suspended", lambda *args, **kwargs: None)
    app.dependency_overrides[get_current_user] = lambda: StudioUser(USER_ID, "creator@example.test", "creator")
    return TestClient(app)


def test_enabled_admission_blocks_chat_before_provider_when_adapter_unavailable(monkeypatch):
    from app.services.ai_admission_contract import DisabledAdmissionAdapter

    calls = []
    client = _client(monkeypatch, enabled=True, adapter=DisabledAdmissionAdapter(), provider_calls=calls)
    try:
        response = client.post("/api/chat", json={"message": "hello"}, headers={"Idempotency-Key": "req-1"})
        assert response.status_code == 503
        assert calls == []
    finally:
        app.dependency_overrides.clear()


def test_enabled_admission_requires_idempotency_key_before_provider(monkeypatch):
    from app.services.ai_admission_contract import DisabledAdmissionAdapter

    calls = []
    client = _client(monkeypatch, enabled=True, adapter=DisabledAdmissionAdapter(), provider_calls=calls)
    try:
        response = client.post("/api/prompts", json={"idea": "a forest"})
        assert response.status_code == 400
        assert calls == []
    finally:
        app.dependency_overrides.clear()


def test_admitted_decision_reaches_provider_gate(monkeypatch):
    adapter = AdmittingAdapter(AdmissionDecision(AdmissionStatus.ADMITTED, reservation_id="r-1"))
    calls = []
    client = _client(monkeypatch, enabled=True, adapter=adapter, provider_calls=calls)
    try:
        response = client.post("/api/chat", json={"message": "hello"}, headers={"Idempotency-Key": "req-1"})
        # ask_ai is mocked to return None; this test only verifies the admission gate
        # was passed before provider invocation, not a complete provider response.
        assert adapter.calls and adapter.calls[0].request_id == "req-1"
        assert calls == ["provider"]
        assert response.status_code == 502
    finally:
        app.dependency_overrides.clear()


def test_disabled_feature_flag_preserves_existing_route_behavior(monkeypatch):
    from app.services.ai_admission_contract import DisabledAdmissionAdapter

    calls = []
    client = _client(monkeypatch, enabled=False, adapter=DisabledAdmissionAdapter(), provider_calls=calls)
    try:
        response = client.post("/api/chat", json={"message": "hello"})
        assert calls == ["provider"]
        assert response.status_code == 502
    finally:
        app.dependency_overrides.clear()


class RejectingAdapter:
    def reserve(self, request):
        raise AdmissionRejected("daily_limit")


def test_rejected_admission_returns_429_without_provider_call(monkeypatch):
    calls = []
    client = _client(monkeypatch, enabled=True, adapter=RejectingAdapter(), provider_calls=calls)
    try:
        response = client.post("/api/chat", json={"message": "hello"}, headers={"Idempotency-Key": "req-1"})
        assert response.status_code == 429
        assert calls == []
    finally:
        app.dependency_overrides.clear()
