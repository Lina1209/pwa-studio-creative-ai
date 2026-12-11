import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main
from app.core.config import Settings
from app.services.auth import StudioUser, get_current_user

USER_A = "11111111-1111-4111-8111-111111111111"
USER_B = "22222222-2222-4222-8222-222222222222"
CHARACTER = "33333333-3333-4333-8333-333333333333"
ASSET = "44444444-4444-4444-8444-444444444444"


class CharacterMediaApiOwnershipTests(unittest.TestCase):
    def setUp(self):
        self.user = StudioUser(user_id=USER_A, email="a@example.com", role="creator")
        main.app.dependency_overrides[get_current_user] = lambda: self.user
        self.suspension_patch = patch.object(main, "ensure_user_not_suspended")
        self.suspension_patch.start()
        self.addCleanup(self.suspension_patch.stop)
        self.client = TestClient(main.app)
        self.addCleanup(self.client.close)
        self.addCleanup(main.app.dependency_overrides.clear)

    def test_missing_bearer_token_is_rejected(self):
        main.app.dependency_overrides.clear()
        settings_patch = patch(
            "app.services.auth.get_settings",
            return_value=Settings(supabase_url="https://example.supabase.co"),
        )
        settings_patch.start()
        self.addCleanup(settings_patch.stop)

        response = self.client.get("/api/characters")

        self.assertEqual(response.status_code, 401)

    @patch.object(main, "list_media", return_value={"items": []})
    def test_media_query_cannot_spoof_owner_id(self, list_media_mock):
        response = self.client.get(f"/api/media?owner_id={USER_B}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list_media_mock.call_args.args[1], USER_A)

    @patch.object(main, "create_character", return_value={"id": CHARACTER, "name": "Mira"})
    def test_character_create_uses_authenticated_owner_not_body_owner(self, create_mock):
        response = self.client.post(
            "/api/characters",
            json={
                "name": "Mira",
                "description": "Test character",
                "appearance_notes": "",
                "owner_id": USER_B,
            },
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(create_mock.call_args.args[1], USER_A)

    @patch.object(main, "list_character_references", return_value=[])
    def test_reference_listing_passes_authenticated_owner(self, list_refs_mock):
        response = self.client.get(f"/api/characters/{CHARACTER}/references")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list_refs_mock.call_args.args[1:], (USER_A, CHARACTER))

    @patch.object(main, "add_character_reference", return_value={"linked": True})
    def test_attach_reference_passes_authenticated_owner(self, attach_mock):
        response = self.client.post(
            f"/api/characters/{CHARACTER}/references/{ASSET}"
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(attach_mock.call_args.args[1:], (USER_A, CHARACTER, ASSET))

    @patch.object(main, "get_media", return_value={
        "id": ASSET,
        "file_name": "private.jpg",
        "file_type": "image/jpeg",
        "metadata": {"category": "background"},
    })
    def test_media_asset_route_uses_authenticated_owner(self, get_media_mock):
        response = self.client.get(f"/api/media/{ASSET}?owner_id={USER_B}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_media_mock.call_args.args[1:], (USER_A, ASSET))
        self.assertNotIn("storage_path", response.json())
        self.assertNotIn("signed_url", response.json().get("metadata", {}))

    @patch.object(main, "preview_media", return_value={"url": "https://private.example/preview"})
    def test_media_preview_route_uses_authenticated_owner(self, preview_mock):
        response = self.client.get(f"/api/media/{ASSET}/preview?owner_id={USER_B}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(preview_mock.call_args.args[1:], (USER_A, ASSET, None))

    @patch.object(main, "download_media", return_value={"url": "https://private.example/download"})
    def test_media_download_route_uses_authenticated_owner(self, download_mock):
        response = self.client.post(f"/api/media/{ASSET}/download?owner_id={USER_B}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(download_mock.call_args.args[1:], (USER_A, ASSET))


if __name__ == "__main__":
    unittest.main()
