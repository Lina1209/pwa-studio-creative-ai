"""Route-level tests for the fail-closed Pixel Work API boundary."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.services import auth
from app.services.auth import StudioUser, get_current_user
from app.services.pixel_work_api import router


@pytest.fixture
def app():
    application = FastAPI()
    application.include_router(router, prefix="/api/pixel-work")
    return application


def test_missing_bearer_token_is_401_when_auth_is_configured(app, monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(supabase_url="https://auth.example.test"))
    response = TestClient(app).post(
        "/api/pixel-work/plan",
        json={"instruction": "Review the repository", "task_kind": "repository_audit"},
    )
    assert response.status_code == 401


def test_unrecognized_role_is_forbidden(app):
    app.dependency_overrides[get_current_user] = lambda: StudioUser(
        user_id="verified-user", email=None, role="guest"
    )
    response = TestClient(app).post(
        "/api/pixel-work/plan",
        json={"instruction": "Review the repository", "task_kind": "repository_audit"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "extra_field",
    [
        {"requested_by_user_id": "attacker"},
        {"budget_account_id": "attacker-account"},
        {"model": "expensive-model"},
        {"price": 1},
        {"owner_approved": True},
        {"tools": ["deploy"]},
    ],
)
def test_client_cannot_override_server_owned_fields(app, extra_field):
    app.dependency_overrides[get_current_user] = lambda: StudioUser(
        user_id="verified-user", email=None, role="creator"
    )
    payload = {
        "instruction": "Review the repository",
        "task_kind": "repository_audit",
        **extra_field,
    }
    response = TestClient(app).post("/api/pixel-work/plan", json=payload)
    assert response.status_code == 422


def test_authenticated_request_fails_closed_without_adapter_and_creates_nothing(app):
    app.dependency_overrides[get_current_user] = lambda: StudioUser(
        user_id="verified-user", email=None, role="creator"
    )
    response = TestClient(app).post(
        "/api/pixel-work/plan",
        json={"instruction": "Review the repository", "task_kind": "repository_audit"},
    )
    assert response.status_code == 503
    assert response.json()["detail"] == "Pixel Work admission is not configured; no task was created."


def test_invalid_task_kind_is_rejected(app):
    app.dependency_overrides[get_current_user] = lambda: StudioUser(
        user_id="verified-user", email=None, role="creator"
    )
    response = TestClient(app).post(
        "/api/pixel-work/plan",
        json={"instruction": "Review the repository", "task_kind": "deploy"},
    )
    assert response.status_code == 422



def test_task_creation_stays_disabled_by_default(app, monkeypatch):
    from app.services import pixel_work_api
    app.dependency_overrides[get_current_user] = lambda: StudioUser(
        user_id="11111111-1111-4111-8111-111111111111", email=None, role="creator"
    )
    monkeypatch.setattr(pixel_work_api, "get_settings", lambda: SimpleNamespace(pixel_work_admission_enabled=False))
    response = TestClient(app).post(
        "/api/pixel-work/tasks",
        headers={"Idempotency-Key": "request-0001"},
        json={"instruction": "Review the repository", "task_kind": "repository_audit"},
    )
    assert response.status_code == 503
    assert "no task was created" in response.json()["detail"]


def test_task_creation_passes_verified_principal_and_idempotency_to_adapter(app, monkeypatch):
    from app.services import pixel_work_api
    verified = StudioUser(
        user_id="11111111-1111-4111-8111-111111111111", email=None, role="creator"
    )
    app.dependency_overrides[get_current_user] = lambda: verified
    monkeypatch.setattr(pixel_work_api, "get_settings", lambda: SimpleNamespace(pixel_work_admission_enabled=True))
    captured = {}

    class FakeAdapter:
        def __init__(self, settings):
            pass

        def admit(self, **kwargs):
            captured.update(kwargs)
            return {"task_id": "task-1", "status": "queued", "created": True}

    monkeypatch.setattr(pixel_work_api, "SupabasePixelWorkAdmissionAdapter", FakeAdapter)
    response = TestClient(app).post(
        "/api/pixel-work/tasks",
        headers={"Idempotency-Key": "request-0002"},
        json={"instruction": "Review the repository", "task_kind": "repository_audit"},
    )
    assert response.status_code == 202
    assert captured["principal"] is verified
    assert captured["idempotency_key"] == "request-0002"
    assert captured["instruction"] == "Review the repository"


def test_task_status_requires_authorized_role(app):
    app.dependency_overrides[get_current_user] = lambda: StudioUser(
        user_id="11111111-1111-4111-8111-111111111111", email=None, role="guest"
    )
    response = TestClient(app).get("/api/pixel-work/tasks/22222222-2222-4222-8222-222222222222")
    assert response.status_code == 403
