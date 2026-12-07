import sys
import unittest
from unittest.mock import MagicMock, patch

# The API module imports the AI provider at startup. These route tests never call it.
sys.modules.setdefault("litellm", MagicMock(completion=MagicMock()))

from fastapi.testclient import TestClient

from app import main
from app.core.config import Settings
from app.services.auth import StudioUser

OWNER = "11111111-1111-4111-8111-111111111111"


class PrivateMediaRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.original_overrides = dict(main.app.dependency_overrides)
        main.app.dependency_overrides[main.get_current_user] = lambda: StudioUser(
            user_id=OWNER, email="creator@example.test", role="creator"
        )

    def tearDown(self):
        main.app.dependency_overrides.clear()
        main.app.dependency_overrides.update(self.original_overrides)

    def test_media_list_ignores_attempt_to_supply_another_owner(self):
        with patch.object(main, "ensure_user_not_suspended"), patch.object(
            main, "list_media", return_value={"items": [], "limit": 30, "offset": 0}
        ) as list_mock:
            response = self.client.get(
                "/api/media?owner_id=22222222-2222-4222-8222-222222222222"
            )
        self.assertEqual(response.status_code, 200)
        list_mock.assert_called_once_with(main.settings, OWNER, limit=30, offset=0)

    def test_upload_route_passes_authenticated_owner_and_file_to_service(self):
        with patch.object(main, "ensure_user_not_suspended"), patch.object(
            main, "upload_media", return_value={"id": "asset-id", "file_name": "safe.png"}
        ) as upload_mock:
            response = self.client.post(
                "/api/media/upload",
                files={"file": ("photo.png", b"fake-content", "image/png")},
                headers={"Idempotency-Key": "route-upload-key-01"},
            )
        self.assertEqual(response.status_code, 201)
        args = upload_mock.call_args.args
        self.assertEqual(args[1], OWNER)
        self.assertEqual(args[3], "photo.png")
        self.assertEqual(args[4], "image/png")
        self.assertEqual(args[6], "route-upload-key-01")


    def test_upload_route_forwards_optional_project_id(self):
        project_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        with patch.object(main, "ensure_user_not_suspended"), patch.object(
            main, "upload_media", return_value={"id": "asset-id", "project_id": project_id}
        ) as upload_mock:
            response = self.client.post(
                "/api/media/upload?project_id=" + project_id,
                files={"file": ("photo.png", b"fake-content", "image/png")},
            )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(upload_mock.call_args.args[5], project_id)

    def test_download_route_uses_authenticated_owner(self):
        with patch.object(main, "ensure_user_not_suspended"), patch.object(
            main, "download_media", return_value={"stream": "mock"}
        ) as download_mock:
            response = self.client.post("/api/media/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/download")
        self.assertEqual(response.status_code, 200)
        download_mock.assert_called_once_with(
            main.settings, OWNER, "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        )

    def test_media_list_requires_a_bearer_session(self):
        main.app.dependency_overrides.clear()
        with patch("app.services.auth.get_settings", return_value=Settings(
            supabase_url="https://example.supabase.co"
        )):
            response = self.client.get("/api/media")
        self.assertEqual(response.status_code, 401)


    def test_private_preview_uses_authenticated_owner_and_range_header(self):
        asset_id = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
        expected = {"preview": "stream"}
        with patch.object(main, "ensure_user_not_suspended"), patch.object(
            main, "preview_media", return_value=expected
        ) as preview_mock:
            response = self.client.get(
                f"/api/media/assets/{asset_id}/content",
                headers={"Range": "bytes=0-15"},
            )
        self.assertEqual(response.status_code, 200)
        preview_mock.assert_called_once_with(
            main.settings, OWNER, asset_id, "bytes=0-15"
        )


    def test_private_preview_requires_a_bearer_session(self):
        main.app.dependency_overrides.clear()
        with patch("app.services.auth.get_settings", return_value=Settings(
            supabase_url="https://example.supabase.co"
        )):
            response = self.client.get(
                "/api/media/assets/aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa/content"
            )
        self.assertEqual(response.status_code, 401)

    def test_private_preview_of_foreign_asset_returns_not_found_for_current_owner(self):
        foreign_asset_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
        with patch.object(main, "ensure_user_not_suspended"), patch.object(
            main,
            "preview_media",
            side_effect=main.HTTPException(status_code=404, detail="Media asset not found."),
        ) as preview_mock:
            response = self.client.get(f"/api/media/assets/{foreign_asset_id}/content")
        self.assertEqual(response.status_code, 404)
        preview_mock.assert_called_once_with(main.settings, OWNER, foreign_asset_id, None)


if __name__ == "__main__":
    unittest.main()
