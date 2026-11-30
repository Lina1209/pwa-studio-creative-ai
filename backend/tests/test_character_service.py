import unittest
from unittest.mock import patch
from fastapi import HTTPException
from app.core.config import Settings
from app.services.character_service import create_character, update_character, add_character_reference, archive_character


class CharacterLibraryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings()
        self.owner = "00000000-0000-0000-0000-000000000001"

    @patch("app.services.character_service._rest", return_value=[{"id": "char-1", "name": "Кати"}])
    def test_create_character_normalizes_name(self, rest):
        result = create_character(self.settings, self.owner, "  Кати  ")
        self.assertEqual(result["name"], "Кати")
        self.assertEqual(rest.call_args.kwargs["json_body"]["owner_id"], self.owner)

    @patch("app.services.character_service._rest", return_value=[])
    def test_update_rejects_cross_owner_or_missing_character(self, rest):
        with self.assertRaises(HTTPException) as raised:
            update_character(self.settings, self.owner, "foreign-id", {"name": "Новый образ"})
        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(rest.call_args.kwargs["params"]["owner_id"], f"eq.{self.owner}")

    @patch("app.services.character_service._rest", side_effect=[
        [{"id": "char-1"}],
        [{"id": "asset-1", "object_path": "00000000-0000-0000-0000-000000000001/images/a.png"}],
        [{"id": "ref-1"}],
    ])
    def test_reference_requires_owned_character_and_image(self, rest):
        result = add_character_reference(self.settings, self.owner, "char-1", "asset-1")
        self.assertTrue(result["attached"])
        self.assertEqual(rest.call_args_list[1].kwargs["params"]["owner_id"], f"eq.{self.owner}")

    @patch("app.services.character_service._rest", return_value=[])
    def test_foreign_image_cannot_be_attached(self, rest):
        with self.assertRaises(HTTPException) as raised:
            add_character_reference(self.settings, self.owner, "char-1", "foreign-asset")
        self.assertEqual(raised.exception.status_code, 404)

    @patch("app.services.character_service._rest", return_value=[{"id": "char-1"}])
    def test_archive_is_non_destructive(self, rest):
        result = archive_character(self.settings, self.owner, "char-1")
        self.assertTrue(result["is_archived"])
        self.assertNotIn("DELETE", [call.args[1] for call in rest.call_args_list])


if __name__ == "__main__":
    unittest.main()
