"""Exercise the actual FastAPI media routes against a disposable local Supabase stack."""
import os
import sys
import types
import uuid

import httpx

API_URL = os.environ["API_URL"].rstrip("/")
ANON_KEY = os.environ["ANON_KEY"]
SERVICE_ROLE_KEY = os.environ["SERVICE_ROLE_KEY"]
os.environ["SUPABASE_URL"] = API_URL
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = SERVICE_ROLE_KEY
os.environ["AI_PROVIDER"] = "ollama"

# The media API does not call an AI provider. Keep this focused CI test light.
litellm_stub = types.ModuleType("litellm")
litellm_stub.completion = lambda **kwargs: None
sys.modules.setdefault("litellm", litellm_stub)

sys.path.insert(0, "backend")
from fastapi.testclient import TestClient
from app.main import app
from app.services.auth import StudioUser, get_current_user

PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d494844520000000100000001"
    "08060000001f15c4890000000b49444154789c636000020000"
    "050001a5f645400000000049454e44ae426082"
)
PASSWORD = "Local-CI-only-Password-123!"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def create_user(email):
    response = httpx.post(
        f"{API_URL}/auth/v1/admin/users",
        headers={"apikey": SERVICE_ROLE_KEY, "Authorization": f"Bearer {SERVICE_ROLE_KEY}"},
        json={"email": email, "password": PASSWORD, "email_confirm": True},
        timeout=15,
    )
    check(response.status_code == 200, f"Auth user creation failed: {response.status_code} {response.text}")
    return response.json()


stamp = uuid.uuid4().hex
owner = create_user(f"media-api-owner-{stamp}@example.test")
other = create_user(f"media-api-other-{stamp}@example.test")
active = {"id": owner["id"], "email": owner["email"]}
app.dependency_overrides[get_current_user] = lambda: StudioUser(
    user_id=active["id"], email=active["email"], role="creator"
)

with TestClient(app) as client:
    headers = {"Authorization": "Bearer local-test-session"}

    def api(method, path, **kwargs):
        response = client.request(method, path, headers=headers, **kwargs)
        check(response.status_code < 400, f"{method} {path}: {response.status_code} {response.text}")
        return response

    def upload_image(name):
        prepared = api(
            "POST", "/api/media/uploads/prepare",
            json={"file_name": name, "mime_type": "image/png", "file_size_bytes": len(PNG)},
        ).json()
        upload = httpx.put(
            prepared["upload_url"],
            headers={"Content-Type": "image/png", "x-upsert": "false"},
            content=PNG,
            timeout=20,
        )
        check(upload.status_code in (200, 201), f"Signed upload failed: {upload.status_code} {upload.text}")
        completed = api(
            "POST", "/api/media/uploads/complete",
            json={
                "asset_id": prepared["asset_id"],
                "file_name": name,
                "mime_type": "image/png",
                "file_size_bytes": len(PNG),
            },
        ).json()
        return completed

    first = upload_image("integration-one.png")
    second = upload_image("integration-copy.png")
    check(first["id"] != second["id"], "Separate uploads should remain separate canonical assets")
    check(first["metadata"]["sha256"] == second["metadata"]["sha256"], "Server-side SHA-256 verification mismatch")

    listed = api("GET", "/api/media/assets").json()
    check({first["id"], second["id"]}.issubset({row["id"] for row in listed}), "Uploaded assets missing from owner listing")
    detail = api("GET", f"/api/media/assets/{first['id']}").json()
    check(detail["file_name"] == "integration-one.png", "Asset detail did not return expected file")
    check("storage_path" not in detail and "owner_id" not in detail, "Private storage metadata leaked from API")

    duplicates = api("GET", f"/api/media/assets/{first['id']}/duplicates").json()
    check(second["id"] in {row["id"] for row in duplicates}, "Exact duplicate was not found by verified SHA-256")

    link = api(
        "POST", "/api/media/links",
        json={
            "asset_id": first["id"],
            "workspace_key": "mini_cinema",
            "relation_type": "reference",
            "metadata": {"label": "CI reference", "private_field": "must-not-leak"},
        },
    ).json()
    check(link["asset_id"] == first["id"], "Workspace link did not reference the uploaded asset")
    check("private_field" not in link["metadata"], "Unsafe link metadata was exposed")
    links = api("GET", "/api/media/links?workspace_key=mini_cinema").json()
    check(link["id"] in {row["id"] for row in links}, "Workspace link missing from list")

    download = api("GET", f"/api/media/assets/{first['id']}/download").json()
    downloaded = httpx.get(download["signed_url"], timeout=20)
    check(downloaded.status_code == 200 and downloaded.content == PNG, "Backend signed download returned incorrect bytes")

    archived = api("POST", f"/api/media/assets/{first['id']}/archive").json()
    check(archived["archived"] is True, "Archive endpoint did not archive the asset")
    active_ids = {row["id"] for row in api("GET", "/api/media/assets").json()}
    archived_ids = {row["id"] for row in api("GET", "/api/media/assets?archived_only=true").json()}
    check(first["id"] not in active_ids and first["id"] in archived_ids, "Active/archive list filters are incorrect")

    hidden_links = api("GET", "/api/media/links?workspace_key=mini_cinema").json()
    check(link["id"] not in {row["id"] for row in hidden_links}, "Archived asset link appeared in normal workspace listing")
    with TestClient(app) as other_client:
        active["id"], active["email"] = other["id"], other["email"]
        foreign = other_client.get(f"/api/media/assets/{first['id']}", headers=headers)
        check(foreign.status_code == 404, "Another account could read the asset detail")
        foreign_download = other_client.get(f"/api/media/assets/{first['id']}/download", headers=headers)
        check(foreign_download.status_code == 404, "Another account could request the asset download")
    active["id"], active["email"] = owner["id"], owner["email"]

    restored = api("POST", f"/api/media/assets/{first['id']}/restore").json()
    check(restored["archived"] is False, "Restore endpoint did not restore the asset")
    restored_links = api("GET", "/api/media/links?workspace_key=mini_cinema").json()
    check(link["id"] in {row["id"] for row in restored_links}, "Restored asset link did not reappear")
    unlinked = api("DELETE", f"/api/media/links/{link['id']}").json()
    check(unlinked["unlinked"] is True, "Unlink endpoint did not confirm unlink")
    check(api("GET", f"/api/media/assets/{first['id']}").status_code == 200, "Unlink deleted the canonical asset")

    print("PASS: FastAPI media routes + real local Supabase signed upload/download + SHA-256 duplicates + links + archive/restore + owner isolation")
