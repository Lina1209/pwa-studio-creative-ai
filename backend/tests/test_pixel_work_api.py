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
