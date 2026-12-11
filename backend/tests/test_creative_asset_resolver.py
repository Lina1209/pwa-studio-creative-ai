import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.services.creative_asset_resolver import resolve_creative_request

OWNER = "11111111-1111-4111-8111-111111111111"
CHARACTER = "33333333-3333-4333-8333-333333333333"
REFERENCE = "44444444-4444-4444-8444-444444444444"
BACKGROUND = "55555555-5555-4555-8555-555555555555"


class CreativeAssetResolverTests(unittest.TestCase):
    @patch("app.services.creative_asset_resolver.get_media")
    @patch("app.services.creative_asset_resolver.list_character_references")
    @patch("app.services.creative_asset_resolver.list_characters")
    def test_resolves_existing_owner_scoped_assets(self, list_chars, list_refs, get_media):
        list_chars.return_value = [{"id": CHARACTER, "name": "Hero"}]
        list_refs.return_value = [{
            "asset_id": REFERENCE, "file_name": "portrait.png", "file_type": "image/png"
        }]
        get_media.return_value = {
            "id": BACKGROUND,
            "file_name": "set.jpg",
            "file_type": "image/jpeg",
            "metadata": {"category": "background"},
        }

        request = resolve_creative_request(
            object(), OWNER,
            character_id=CHARACTER,
            reference_asset_id=REFERENCE,
            background_asset_id=BACKGROUND,
            idempotency_key="creative-001",
        )

        self.assertEqual(request.owner_id, OWNER)
        self.assertEqual(request.character.character_id, CHARACTER)
        self.assertEqual(request.reference_asset.media_type, "image")
        self.assertEqual(request.background_asset.category, "background")
        list_chars.assert_called_once_with(unittest.mock.ANY, OWNER, limit=100, offset=0)
        list_refs.assert_called_once_with(unittest.mock.ANY, OWNER, CHARACTER, limit=50, offset=0)
        get_media.assert_called_once_with(unittest.mock.ANY, OWNER, BACKGROUND)

    @patch("app.services.creative_asset_resolver.get_media")
    @patch("app.services.creative_asset_resolver.list_character_references")
    @patch("app.services.creative_asset_resolver.list_characters")
    def test_rejects_character_not_in_owner_library(self, list_chars, list_refs, get_media):
        list_chars.return_value = []

        with self.assertRaises(HTTPException) as caught:
            resolve_creative_request(
                object(), OWNER,
                character_id=CHARACTER,
                reference_asset_id=REFERENCE,
                background_asset_id=BACKGROUND,
                idempotency_key="creative-002",
            )

        self.assertEqual(caught.exception.status_code, 404)
        list_refs.assert_not_called()
        get_media.assert_not_called()

    @patch("app.services.creative_asset_resolver.get_media")
    @patch("app.services.creative_asset_resolver.list_character_references")
    @patch("app.services.creative_asset_resolver.list_characters")
    def test_rejects_reference_not_linked_to_selected_character(self, list_chars, list_refs, get_media):
        list_chars.return_value = [{"id": CHARACTER}]
        list_refs.return_value = []

        with self.assertRaises(HTTPException) as caught:
            resolve_creative_request(
                object(), OWNER,
                character_id=CHARACTER,
                reference_asset_id=REFERENCE,
                background_asset_id=BACKGROUND,
                idempotency_key="creative-003",
            )

        self.assertEqual(caught.exception.status_code, 404)
        get_media.assert_not_called()

    @patch("app.services.creative_asset_resolver.get_media")
    @patch("app.services.creative_asset_resolver.list_character_references")
    @patch("app.services.creative_asset_resolver.list_characters")
    def test_narration_asset_is_resolved_through_media_library(self, list_chars, list_refs, get_media):
        list_chars.return_value = [{"id": CHARACTER}]
        list_refs.return_value = [{
            "asset_id": REFERENCE, "file_type": "image/webp"
        }]
        get_media.side_effect = [
            {"id": BACKGROUND, "file_type": "image/jpeg", "metadata": {"category": "background"}},
            {"id": "66666666-6666-4666-8666-666666666666", "file_type": "audio/webm",
             "metadata": {"category": "voice", "storage_path": "must-not-leak"}},
        ]

        request = resolve_creative_request(
            object(), OWNER,
            character_id=CHARACTER,
            reference_asset_id=REFERENCE,
            background_asset_id=BACKGROUND,
            narration_asset_id="66666666-6666-4666-8666-666666666666",
            idempotency_key="creative-004",
        )

        self.assertEqual(request.narration_asset.media_type, "audio")
        self.assertEqual(request.narration_asset.category, "voice")
        self.assertFalse(hasattr(request.narration_asset, "storage_path"))
        self.assertEqual(get_media.call_count, 2)

    @patch("app.services.creative_asset_resolver.get_media")
    @patch("app.services.creative_asset_resolver.list_character_references")
    @patch("app.services.creative_asset_resolver.list_characters")
    def test_foreign_background_asset_is_rejected_by_owner_scoped_media_lookup(self, list_chars, list_refs, get_media):
        list_chars.return_value = [{"id": CHARACTER}]
        list_refs.return_value = [{"asset_id": REFERENCE, "file_type": "image/png"}]
        get_media.side_effect = HTTPException(status_code=404, detail="Media asset not found.")

        with self.assertRaises(HTTPException) as caught:
            resolve_creative_request(
                object(), OWNER,
                character_id=CHARACTER,
                reference_asset_id=REFERENCE,
                background_asset_id=BACKGROUND,
                idempotency_key="creative-005",
            )

        self.assertEqual(caught.exception.status_code, 404)
        get_media.assert_called_once_with(unittest.mock.ANY, OWNER, BACKGROUND)

    @patch("app.services.creative_asset_resolver.get_media")
    @patch("app.services.creative_asset_resolver.list_character_references")
    @patch("app.services.creative_asset_resolver.list_characters")
    def test_resolved_background_contains_no_storage_path_or_url(self, list_chars, list_refs, get_media):
        list_chars.return_value = [{"id": CHARACTER}]
        list_refs.return_value = [{"asset_id": REFERENCE, "file_type": "image/png"}]
        get_media.return_value = {
            "id": BACKGROUND,
            "file_type": "image/jpeg",
            "metadata": {"category": "background"},
        }

        request = resolve_creative_request(
            object(), OWNER,
            character_id=CHARACTER,
            reference_asset_id=REFERENCE,
            background_asset_id=BACKGROUND,
            idempotency_key="creative-006",
        )

        self.assertEqual(request.background_asset.asset_id, BACKGROUND)
        self.assertFalse(hasattr(request.background_asset, "storage_path"))
        self.assertFalse(hasattr(request.background_asset, "signed_url"))


if __name__ == "__main__":
    unittest.main()
