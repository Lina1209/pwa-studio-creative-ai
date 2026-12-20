import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_service import _public_asset, get_media, list_media

OWNER = "11111111-1111-4111-8111-111111111111"


class MediaLibraryQueryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_media_test",
        )

    @patch("app.services.media_service.httpx.Client")
    def test_search_filter_and_sort_are_owner_scoped_and_sanitized(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        result = list_media(
            self.settings, OWNER, limit=50, offset=100,
            query="mini,(film)*", media_filter="video", sort="oldest",
        )

        self.assertEqual(result["items"], [])
        params = client.get.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["order"], "created_at.asc,id.asc")
        self.assertEqual(params["limit"], "50")
        self.assertEqual(params["offset"], "100")
        self.assertIn("file_type.like.video/*", params["and"])
        self.assertIn("file_name.ilike.*mini film*", params["and"])
        self.assertNotIn("(", params["and"].split("file_name.ilike.*")[1].split("*")[0])

    @patch("app.services.media_service.httpx.Client")
    def test_favorite_and_archive_are_server_side_filters(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        list_media(self.settings, OWNER, media_filter="favorite")
        favorite_params = client.get.call_args.kwargs["params"]
        self.assertIn("metadata->>is_favorite.eq.true", favorite_params["and"])
        self.assertIn("metadata->>is_archived.is.null", favorite_params["and"])

        list_media(self.settings, OWNER, media_filter="archived")
        archive_params = client.get.call_args.kwargs["params"]
        self.assertIn("metadata->>is_archived.eq.true", archive_params["and"])

    @patch("app.services.media_service.httpx.Client")
    def test_video_content_category_filter_is_scoped_to_video_assets(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        list_media(self.settings, OWNER, media_filter="video:mini_film")
        params = client.get.call_args.kwargs["params"]
        self.assertIn("file_type.like.video/*", params["and"])
        self.assertIn("metadata->>category.eq.mini_film", params["and"])

    @patch("app.services.media_service.httpx.Client")
    def test_trash_filter_only_returns_trashed_owner_assets(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        list_media(self.settings, OWNER, media_filter="trash")

        params = client.get.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertIn("metadata->>deletion_status.eq.trashed", params["and"])
        self.assertNotIn("deletion_status.is.null", params["and"])
        self.assertNotIn("metadata->>is_archived.eq.true", params["and"])

    def test_rejects_unknown_filter_and_sort(self):
        with self.assertRaises(HTTPException) as bad_filter:
            list_media(self.settings, OWNER, media_filter="unknown")
        self.assertEqual(bad_filter.exception.status_code, 422)
        with self.assertRaises(HTTPException) as bad_sort:
            list_media(self.settings, OWNER, sort="random")
        self.assertEqual(bad_sort.exception.status_code, 422)

    def test_public_asset_never_exposes_storage_metadata(self):
        item = _public_asset({
            "id": "asset-1", "file_name": "voice.webm", "file_type": "audio/webm",
            "storage_path": "private/path", "metadata": {
                "tags": ["voice"], "storage_path": "private/path", "signed_url": "secret",
            },
        })
        self.assertNotIn("storage_path", item)
        self.assertNotIn("storage_path", item["metadata"])
        self.assertNotIn("signed_url", item["metadata"])
        self.assertEqual(item["metadata"]["tags"], ["voice"])

    @patch("app.services.media_service.httpx.Client")
    def test_get_media_is_owner_scoped_and_returns_404_for_foreign_asset(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            get_media(self.settings, OWNER, "55555555-5555-4555-8555-555555555555")

        self.assertEqual(caught.exception.status_code, 404)
        params = client.get.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["id"], "eq.55555555-5555-4555-8555-555555555555")
        # Direct metadata reads must not expose trashed assets by guessing their UUID.
        self.assertEqual(params["or"], "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)")

    @patch("app.services.media_service.httpx.Client")
    def test_get_media_sanitizes_private_storage_fields(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [{
            "id": "55555555-5555-4555-8555-555555555555",
            "file_name": "background.jpg",
            "file_type": "image/jpeg",
            "metadata": {
                "category": "background",
                "storage_path": "private/user/background.jpg",
                "signed_url": "https://private.example/signed",
                "tags": ["studio"],
            },
        }]
        response.raise_for_status.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        item = get_media(self.settings, OWNER, "55555555-5555-4555-8555-555555555555")

        self.assertEqual(item["metadata"]["category"], "background")
        self.assertEqual(item["metadata"]["tags"], ["studio"])
        self.assertNotIn("storage_path", item["metadata"])
        self.assertNotIn("signed_url", item["metadata"])


if __name__ == "__main__":
    unittest.main()
