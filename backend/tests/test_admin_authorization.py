from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.services import auth
from app.services.auth import StudioUser, get_current_user, require_admin


OWNER_ID = "11111111-1111-4111-8111-111111111111"
CREATOR_ID = "22222222-2222-4222-8222-222222222222"


def test_admin_route_dependency_inventory():
    expected = {
        ("GET", "/api/admin/me"),
        ("GET", "/api/admin/reports"),
        ("PATCH", "/api/admin/reports/{report_id}"),
        ("POST", "/api/admin/suspensions"),
        ("GET", "/api/admin/suspensions"),
        ("POST", "/api/admin/suspensions/revoke"),
    }
    actual = set()
    for route in app.routes:
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", set()) or set()
        for method in methods & {"GET", "POST", "PATCH"}:
            if path.startswith("/api/admin/"):
                actual.add((method, path))
    assert actual == expected
    for route in app.routes:
        if getattr(route, "path", "").startswith("/api/admin/"):
            assert any(dependency.call is require_admin for dependency in route.dependant.dependencies), route.path


def test_missing_bearer_token_is_401_and_never_reaches_admin_service(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: Settings(supabase_url="https://unit-test.invalid"))
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(require_admin, None)
    client = TestClient(app)
    try:
        response = client.get("/api/admin/reports")
        assert response.status_code == 401
        assert response.json()["detail"] == "A valid sign-in token is required."
    finally:
        app.dependency_overrides.clear()


def test_authenticated_creator_is_403_and_never_reaches_privileged_services(monkeypatch):
    from app import main

    calls = []
    monkeypatch.setattr(main, "list_user_reports", lambda settings: calls.append("reports"))
    monkeypatch.setattr(main, "list_suspensions", lambda settings: calls.append("suspensions"))
    app.dependency_overrides[get_current_user] = lambda: StudioUser(CREATOR_ID, "creator@example.test", "creator")
    client = TestClient(app)
    try:
        for path in ("/api/admin/me", "/api/admin/reports", "/api/admin/suspensions"):
            response = client.get(path)
            assert response.status_code == 403, (path, response.text)
        assert calls == []
    finally:
        app.dependency_overrides.clear()


def test_owner_can_reach_admin_read_routes_with_mocked_services(monkeypatch):
    from app import main

    calls = []
    monkeypatch.setattr(main, "list_user_reports", lambda settings: calls.append("reports") or [])
    monkeypatch.setattr(main, "list_suspensions", lambda settings: calls.append("suspensions") or [])
    app.dependency_overrides[get_current_user] = lambda: StudioUser(OWNER_ID, "owner@example.test", "admin")
    client = TestClient(app)
    try:
        me = client.get("/api/admin/me")
        reports = client.get("/api/admin/reports")
        suspensions = client.get("/api/admin/suspensions")
        assert me.status_code == 200
        assert me.json()["access"] == "owner"
        assert reports.status_code == 200 and reports.json() == []
        assert suspensions.status_code == 200 and suspensions.json() == []
        assert calls == ["reports", "suspensions"]
    finally:
        app.dependency_overrides.clear()
