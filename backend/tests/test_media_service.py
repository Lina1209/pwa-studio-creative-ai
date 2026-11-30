import unittest
from unittest.mock import MagicMock, patch
from uuid import UUID

from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_service import VISIBLE_ASSET_OR_FILTER, get_media, list_media

OWNER = "11111111-1111-4111-8111-111111111111"
ASSET = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


class MediaServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-server-key",
        )
        self.row = {
            "id": ASSET,
            "project_id": None,
            "file_name": "private.png",
            "file_type": "image/png",
            "created_at": "2026-11-30T00:00:00+00:00",
            "metadata": {
                "width": 512,
                "storage_path": "owner/private.png",
                "nested": {"signed_url": "secret", "caption": "A test"},
            },
        }

    def _client(self, rows):
        response = MagicMock()
        response.json.return_value = rows
        response.raise_for_status.return_value = None
        client = MagicMock()
        client.get.return_value = response
        manager = MagicMock()
        manager.__enter__.return_value = client
        manager.__exit__.return_value = None
        return manager, client

    @patch("app.services.media_service.httpx.Client")
    def test_list_is_owner_scoped_and_redacts_private_metadata(self, client_factory):
        manager, client = self._client([self.row])
        client_factory.return_value = manager

        result = list_media(self.settings, OWNER, limit=20, offset=0)

        self.assertEqual(len(result["items"]), 1)
        item = result["items"][0]
        self.assertEqual(item["file_name"], "private.png")
        self.assertEqual(item["metadata"]["width"], 512)
        self.assertNotIn("storage_path", item["metadata"])
        self.assertNotIn("deletion_status", item["metadata"])
        self.assertNotIn("signed_url", item["metadata"]["nested"])
        self.assertNotIn("storage_path", item)
        params = client.get.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertNotIn("storage_path", params["select"])
        self.assertEqual(params["or"], VISIBLE_ASSET_OR_FILTER)

    @patch("app.services.media_service.httpx.Client")
    def test_get_uses_owner_filter_and_returns_safe_asset(self, client_factory):
        manager, client = self._client([self.row])
        client_factory.return_value = manager

        result = get_media(self.settings, OWNER, ASSET)

        self.assertEqual(result["id"], ASSET)
        params = client.get.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["id"], f"eq.{ASSET}")
        self.assertEqual(params["limit"], "1")
        self.assertEqual(params["or"], VISIBLE_ASSET_OR_FILTER)

    @patch("app.services.media_service.httpx.Client")
    def test_asset_not_owned_or_missing_is_not_found(self, client_factory):
        manager, _ = self._client([])
        client_factory.return_value = manager

        with self.assertRaises(HTTPException) as caught:
            get_media(self.settings, OWNER, ASSET)
        self.assertEqual(caught.exception.status_code, 404)

    @patch("app.services.media_service.httpx.Client")
    def test_invalid_owner_is_rejected_before_supabase_call(self, client_factory):
        with self.assertRaises(HTTPException) as caught:
            list_media(self.settings, "not-a-uuid")
        self.assertEqual(caught.exception.status_code, 401)
        client_factory.assert_not_called()

    def test_unconfigured_server_key_fails_closed(self):
        settings = Settings(supabase_url="https://example.supabase.co")
        with self.assertRaises(HTTPException) as caught:
            list_media(settings, OWNER)
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
