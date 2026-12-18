import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.character_service import (
    add_character_reference,
    create_character,
    delete_character,
    list_characters,
    list_character_references,
    remove_character_reference,
    update_character,
    _is_owned_image_path,
)

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
CHARACTER = "33333333-3333-4333-8333-333333333333"
ASSET = "44444444-4444-4444-8444-444444444444"


class CharacterLibraryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="eyJtest-server-key",
        )

    @patch("app.services.character_service._request")
    def test_list_is_scoped_to_authenticated_owner(self, request):
        request.return_value = [{"id": CHARACTER, "name": "Lina"}]
        result = list_characters(self.settings, OWNER)
        self.assertEqual(result[0]["name"], "Lina")
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch("app.services.character_service._request")
    def test_create_trims_fields_and_sets_server_owner(self, request):
        request.return_value = [{"id": CHARACTER, "name": "Mira"}]
        result = create_character(self.settings, OWNER, name=" Mira ", description=" hero ")
        self.assertEqual(result["id"], CHARACTER)
        payload = request.call_args.kwargs["payload"]
        self.assertEqual(payload["owner_id"], OWNER)
        self.assertEqual(payload["name"], "Mira")
        self.assertEqual(payload["description"], "hero")

    @patch("app.services.character_service._request")
    def test_create_rejects_empty_name_before_storage(self, request):
        with self.assertRaises(HTTPException) as caught:
            create_character(self.settings, OWNER, name="   ")
        self.assertEqual(caught.exception.status_code, 422)
        request.assert_not_called()

    @patch("app.services.character_service._request")
    def test_update_checks_ownership_before_patch(self, request):
        request.side_effect = [
            [{"id": CHARACTER, "owner_id": OWNER}],
            [{"id": CHARACTER, "name": "Updated"}],
        ]
        result = update_character(self.settings, OWNER, CHARACTER, {"name": " Updated "})
        self.assertEqual(result["name"], "Updated")
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch("app.services.character_service._request")
    def test_update_cannot_access_another_users_character(self, request):
        request.return_value = []
        with self.assertRaises(HTTPException) as caught:
            update_character(self.settings, OWNER, CHARACTER, {"name": "Stolen"})
        self.assertEqual(caught.exception.status_code, 404)
        request.assert_called_once()

    @patch("app.services.character_service._request")
    def test_delete_is_owner_scoped(self, request):
        request.return_value = [{"id": CHARACTER}]
        result = delete_character(self.settings, OWNER, CHARACTER)
        self.assertTrue(result["deleted"])
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch("app.services.character_service._request")
    def test_reference_requires_owned_image_asset(self, request):
        request.side_effect = [
            [{"id": CHARACTER}],
            [],
        ]
        with self.assertRaises(HTTPException) as caught:
            add_character_reference(self.settings, OWNER, CHARACTER, ASSET)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch("app.services.character_service._request")
    def test_reference_rejects_non_image_asset(self, request):
        request.side_effect = [
            [{"id": CHARACTER}],
            [{"id": ASSET, "file_type": "video/mp4", "storage_path": f"{OWNER}/videos/clip.mp4"}],
        ]
        with self.assertRaises(HTTPException) as caught:
            add_character_reference(self.settings, OWNER, CHARACTER, ASSET)
        self.assertEqual(caught.exception.status_code, 415)

    def test_storage_path_must_be_inside_the_authenticated_owner_namespace(self):
        self.assertTrue(_is_owned_image_path(f"{OWNER}/images/portrait.png", OWNER))
        self.assertFalse(_is_owned_image_path(f"{OTHER}/images/portrait.png", OWNER))
        self.assertFalse(_is_owned_image_path(f"{OWNER}/images/../other.png", OWNER))
        self.assertFalse(_is_owned_image_path(f"{OWNER}//images/portrait.png", OWNER))
        self.assertFalse(_is_owned_image_path(f"/{OWNER}/images/portrait.png", OWNER))
        self.assertFalse(_is_owned_image_path(f"{OWNER}\\\\images\\\\portrait.png", OWNER))

    @patch("app.services.character_service._request")
    def test_reference_rejects_asset_path_outside_owner_namespace(self, request):
        request.side_effect = [
            [{"id": CHARACTER}],
            [{"id": ASSET, "file_type": "image/png", "storage_path": f"{OTHER}/images/portrait.png"}],
        ]
        with self.assertRaises(HTTPException) as caught:
            add_character_reference(self.settings, OWNER, CHARACTER, ASSET)
        self.assertEqual(caught.exception.status_code, 404)
        self.assertEqual(request.call_count, 2)

    @patch("app.services.character_service._request")
    def test_reference_rejects_unsafe_image_mime_type(self, request):
        request.side_effect = [
            [{"id": CHARACTER}],
            [{"id": ASSET, "file_type": "image/svg+xml", "storage_path": f"{OWNER}/images/portrait.svg"}],
        ]
        with self.assertRaises(HTTPException) as caught:
            add_character_reference(self.settings, OWNER, CHARACTER, ASSET)
        self.assertEqual(caught.exception.status_code, 415)

    @patch("app.services.character_service._request")
    def test_duplicate_reference_is_idempotent(self, request):
        request.side_effect = [
            [{"id": CHARACTER}],
            [{"id": ASSET, "file_type": "image/png", "storage_path": f"{OWNER}/images/portrait.png"}],
            [{"id": "existing-reference"}],
        ]
        result = add_character_reference(self.settings, OWNER, CHARACTER, ASSET)
        self.assertTrue(result["already_linked"])
        self.assertEqual(request.call_count, 3)

    @patch("app.services.character_service._request")
    def test_concurrent_duplicate_reference_is_idempotent(self, request):
        request.side_effect = [
            [{"id": CHARACTER}],
            [{"id": ASSET, "file_type": "image/png", "storage_path": f"{OWNER}/images/portrait.png"}],
            [],
            HTTPException(status_code=409, detail="Duplicate."),
            [{"id": "winner-reference"}],
        ]
        result = add_character_reference(self.settings, OWNER, CHARACTER, ASSET)
        self.assertTrue(result["already_linked"])
        self.assertEqual(request.call_count, 5)

    @patch("app.services.character_service._request")
    def test_reference_listing_never_returns_storage_paths(self, request):
        request.side_effect = [
            [{"id": CHARACTER}],
            [{"asset_id": ASSET, "created_at": "now"}],
            [{"id": ASSET, "file_name": "portrait.png", "file_type": "image/png", "storage_path": f"{OWNER}/images/portrait.png"}],
        ]
        result = list_character_references(self.settings, OWNER, CHARACTER)
        self.assertEqual(result[0]["file_name"], "portrait.png")
        self.assertNotIn("storage_path", result[0])
        self.assertNotIn("bucket_id", result[0])

    @patch("app.services.character_service._request")
    def test_remove_reference_is_scoped_to_character_and_owner(self, request):
        request.side_effect = [
            [{"id": CHARACTER}],
            [{"asset_id": ASSET}],
        ]
        result = remove_character_reference(self.settings, OWNER, CHARACTER, ASSET)
        self.assertTrue(result["removed"])
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")


if __name__ == "__main__":
    unittest.main()
