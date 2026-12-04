import unittest
from unittest.mock import patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.character_service import (
    add_character_reference,
    archive_character,
    create_character,
    list_characters,
    remove_character_reference,
    update_character,
)


class CharacterLibraryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.owner = "00000000-0000-0000-0000-000000000001"

    @patch("app.services.character_service._rest", return_value=[{"id": "char-1", "name": "Кати"}])
    def test_create_uses_canonical_characters_table(self, rest):
        result = create_character(self.settings, self.owner, "  Кати  ")
        self.assertEqual(result["name"], "Кати")
        self.assertEqual(rest.call_args.args[2], "characters")
        self.assertEqual(rest.call_args.kwargs["json_body"]["owner_id"], self.owner)

    @patch("app.services.character_service._rest", return_value=[])
    def test_update_rejects_cross_owner_or_missing_character(self, rest):
        with self.assertRaises(HTTPException) as raised:
            update_character(self.settings, self.owner, "foreign-id", {"name": "Новый образ"})
        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(rest.call_args.kwargs["params"]["owner_id"], f"eq.{self.owner}")

    @patch("app.services.character_service._rest", return_value=[{"id": "char-1"}])
    def test_archive_is_non_destructive(self, rest):
        result = archive_character(self.settings, self.owner, "char-1")
        self.assertTrue(result["is_archived"])
        self.assertEqual(rest.call_args.args[1], "PATCH")

    @patch("app.services.character_service._rest", side_effect=[
        [{"id": "char-1"}],
        [{"id": "asset-1", "file_type": "image/png",
          "storage_path": "00000000-0000-0000-0000-000000000001/images/a.png"}],
        [{"id": "ref-1"}],
    ])
    def test_reference_requires_owned_character_and_canonical_asset(self, rest):
        result = add_character_reference(self.settings, self.owner, "char-1", "asset-1")
        self.assertTrue(result["attached"])
        self.assertEqual(rest.call_args_list[1].kwargs["params"]["owner_id"], f"eq.{self.owner}")
        self.assertEqual(rest.call_args_list[1].kwargs["params"]["select"], "id,file_type,storage_path")
        self.assertEqual(rest.call_args_list[2].args[2], "character_media_references")

    @patch("app.services.character_service._rest", side_effect=[
        [{"id": "char-1"}],
        [{"id": "asset-1", "file_type": "image/png",
          "storage_path": "00000000-0000-0000-0000-000000000001/images/a.png"}],
    ])
    def test_foreign_asset_cannot_be_attached(self, rest):
        with self.assertRaises(HTTPException) as raised:
            add_character_reference(self.settings, self.owner, "char-1", "foreign-asset")
        self.assertEqual(raised.exception.status_code, 404)

    @patch("app.services.character_service._rest", return_value=[{"id": "char-1"}])
    def test_remove_only_deletes_reference_relation(self, rest):
        remove_character_reference(self.settings, self.owner, "char-1", "asset-1")
        self.assertEqual(rest.call_args.args[1], "DELETE")
        self.assertEqual(rest.call_args.args[2], "character_media_references")

    @patch("app.services.character_service._signed_image_url", return_value="https://signed.example/image.png")
    @patch("app.services.character_service._rest", side_effect=[
        [{"id": "char-1", "name": "Кати", "description": "", "appearance_notes": "",
          "is_archived": False, "created_at": "now", "updated_at": "now"}],
        [{"id": "ref-1", "character_id": "char-1", "asset_id": "asset-1", "created_at": "now"}],
        [{"id": "asset-1", "file_type": "image/png",
          "storage_path": "00000000-0000-0000-0000-000000000001/images/a.png"}],
    ])
    def test_list_returns_owner_scoped_short_lived_reference(self, rest, sign):
        result = list_characters(self.settings, self.owner)
        self.assertEqual(result[0]["references"][0]["image_url"], "https://signed.example/image.png")
        self.assertEqual(result[0]["references"][0]["mime_type"], "image/png")
        self.assertEqual(rest.call_args_list[2].kwargs["params"]["owner_id"], f"eq.{self.owner}")

    @patch("app.services.character_service._rest", return_value=[{"id": "char-1", "name": "Кати"}])
    def test_create_normalizes_name(self, rest):
        result = create_character(self.settings, self.owner, "  Кати  ")
        self.assertEqual(result["name"], "Кати")


if __name__ == "__main__":
    unittest.main()
