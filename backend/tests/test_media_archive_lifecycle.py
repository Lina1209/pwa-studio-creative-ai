import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services import media_library_service as library

OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ASSET = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


class MediaArchiveLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(library, "_request", return_value=[{"id": ASSET, "archived_at": "2026-12-04T12:00:00Z"}])
    def test_archive_changes_only_archive_timestamp(self, request):
        result = library.set_media_asset_archived(self.settings, OWNER, ASSET, archived=True)
        self.assertTrue(result["archived"])
        args = request.call_args
        self.assertEqual(args.args[1:3], ("media_assets", "PATCH"))
        self.assertEqual(args.kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertEqual(args.kwargs["json_body"].keys(), {"archived_at"})
        self.assertEqual(args.kwargs["prefer"], "return=representation")

    @patch.object(library, "_request", return_value=[{"id": ASSET, "archived_at": None}])
    def test_restore_clears_archive_timestamp_without_changing_file_metadata(self, request):
        result = library.set_media_asset_archived(self.settings, OWNER, ASSET, archived=False)
        self.assertFalse(result["archived"])
        self.assertIsNone(result["archived_at"])
        self.assertEqual(request.call_args.kwargs["json_body"], {"archived_at": None})

    @patch.object(library, "_request", side_effect=[[], [{"id": ASSET, "archived_at": "2026-12-04T12:00:00Z"}]])
    def test_repeated_archive_is_idempotent_when_asset_already_archived(self, request):
        result = library.set_media_asset_archived(self.settings, OWNER, ASSET, archived=True)
        self.assertTrue(result["archived"])
        self.assertEqual(request.call_count, 2)

    @patch.object(library, "_request", return_value=[])
    def test_missing_asset_returns_not_found(self, request):
        with self.assertRaises(HTTPException) as error:
            library.set_media_asset_archived(self.settings, OWNER, ASSET, archived=True)
        self.assertEqual(error.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
