import unittest
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.core.config import Settings
from app.services.media_metadata_service import update_media_metadata, _load_raw_asset, set_media_deletion_status

OWNER = "11111111-1111-4111-8111-111111111111"
ASSET = "22222222-2222-4222-8222-222222222222"


class MediaMetadataServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(supabase_url="https://example.supabase.co",
                                 supabase_service_role_key="sb_secret_test")

    @patch("app.services.media_metadata_service.httpx.Client")
    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_updates_only_owner_scoped_asset_and_preserves_existing_metadata(self, get_raw_asset, client_factory):
        get_raw_asset.return_value = {"id": ASSET, "file_name": "voice.webm",
                                  "metadata": {"size_bytes": 1200, "source": "recording", "storage_path": f"{OWNER}/audio/voice.webm", "bucket_id": "studio-media", "deletion_status": "active", "provenance": {"creator_user_id": OWNER, "studio": "voice", "origin": "uploaded", "attribution_version": 1}}}
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [{"id": ASSET, "file_name": "My voice.webm",
                                       "file_type": "audio/webm", "created_at": "2026-12-10",
                                       "metadata": {"size_bytes": 1200, "source": "recording",
                                                    "tags": ["voice"], "is_favorite": True}}]
        response.raise_for_status.return_value = None
        client.patch.return_value = response
        client_factory.return_value = client

        result = update_media_metadata(self.settings, OWNER, ASSET, {
            "file_name": " My voice.webm ", "tags": ["voice", "personal", "voice"],
            "is_favorite": True, "collection": "My voices",
            # Client-supplied attribution fields are intentionally unsupported.
            "metadata": {"provenance": {"creator_user_id": "99999999-9999-4999-8999-999999999999"}},
            "provenance": {"creator_user_id": "99999999-9999-4999-8999-999999999999"},
        })

        self.assertEqual(result["file_name"], "My voice.webm")
        self.assertNotIn("storage_path", result["metadata"])
        self.assertNotIn("bucket_id", result["metadata"])
        self.assertNotIn("deletion_status", result["metadata"])
        body = client.patch.call_args.kwargs["json"]
        self.assertEqual(body["metadata"]["source"], "recording")
        self.assertEqual(body["metadata"]["size_bytes"], 1200)
        self.assertEqual(body["metadata"]["storage_path"], f"{OWNER}/audio/voice.webm")
        self.assertEqual(body["metadata"]["bucket_id"], "studio-media")
        self.assertEqual(body["metadata"]["deletion_status"], "active")
        self.assertEqual(body["metadata"]["provenance"]["creator_user_id"], OWNER)
        self.assertEqual(body["metadata"]["provenance"]["studio"], "voice")
        self.assertEqual(body["metadata"]["tags"], ["voice", "personal"])
        self.assertEqual(client.patch.call_args.kwargs["params"], {
            "id": f"eq.{ASSET}",
            "owner_id": f"eq.{OWNER}",
            "or": "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)",
        })
        self.assertEqual(client.patch.call_args.kwargs["headers"]["Prefer"], "return=representation")

    @patch("app.services.media_metadata_service.httpx.Client")
    def test_raw_lookup_is_owner_scoped_and_keeps_private_metadata(self, client_factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [{
            "id": ASSET, "file_name": "voice.webm",
            "metadata": {"storage_path": f"{OWNER}/audio/voice.webm", "bucket_id": "studio-media", "deletion_status": "active"},
        }]
        response.raise_for_status.return_value = None
        client.get.return_value = response
        client_factory.return_value = client

        from uuid import UUID
        result = _load_raw_asset(self.settings, UUID(OWNER), UUID(ASSET))

        self.assertEqual(result["metadata"]["storage_path"], f"{OWNER}/audio/voice.webm")
        params = client.get.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["id"], f"eq.{ASSET}")
        self.assertEqual(params["or"], "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)")


    @patch("app.services.media_metadata_service.httpx.Client")
    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_trash_marks_owner_asset_without_deleting_storage(self, get_raw_asset, client_factory):
        get_raw_asset.return_value = {"id": ASSET, "file_name": "voice.webm", "metadata": {"deletion_status": "active", "storage_path": f"{OWNER}/audio/voice.webm"}}
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [{"id": ASSET, "file_name": "voice.webm", "file_type": "audio/webm", "metadata": {"deletion_status": "trashed"}}]
        response.raise_for_status.return_value = None
        client.patch.return_value = response
        client_factory.return_value = client

        result = set_media_deletion_status(self.settings, OWNER, ASSET)

        self.assertEqual(result["id"], ASSET)
        self.assertNotIn("deletion_status", result["metadata"])
        get_raw_asset.assert_called_once()
        self.assertTrue(get_raw_asset.call_args.kwargs["include_deleted"])
        self.assertEqual(client.patch.call_args.kwargs["params"], {
            "id": f"eq.{ASSET}",
            "owner_id": f"eq.{OWNER}",
            "or": "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)",
        })
        self.assertEqual(client.patch.call_args.kwargs["json"]["metadata"]["deletion_status"], "trashed")
        self.assertIn("deletion_requested_at", client.patch.call_args.kwargs["json"]["metadata"])
        client.delete.assert_not_called()

    @patch("app.services.media_metadata_service.httpx.Client")
    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_restore_only_accepts_trashed_asset(self, get_raw_asset, client_factory):
        get_raw_asset.return_value = {"id": ASSET, "file_name": "voice.webm", "metadata": {"deletion_status": "trashed", "deletion_requested_at": "2026-12-20T00:00:00+00:00"}}
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [{"id": ASSET, "file_name": "voice.webm", "file_type": "audio/webm", "metadata": {"deletion_status": "active"}}]
        response.raise_for_status.return_value = None
        client.patch.return_value = response
        client_factory.return_value = client

        set_media_deletion_status(self.settings, OWNER, ASSET, restore=True)

        self.assertEqual(client.patch.call_args.kwargs["params"]["or"], "(metadata->>deletion_status.eq.trashed)")
        body = client.patch.call_args.kwargs["json"]["metadata"]
        self.assertEqual(body["deletion_status"], "active")
        self.assertNotIn("deletion_requested_at", body)
        client.delete.assert_not_called()

    @patch("app.services.media_metadata_service.httpx.Client")
    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_concurrent_trash_transition_returns_conflict(self, get_raw_asset, client_factory):
        get_raw_asset.return_value = {"id": ASSET, "file_name": "voice.webm", "metadata": {"deletion_status": "active"}}
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client.patch.return_value = response
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            set_media_deletion_status(self.settings, OWNER, ASSET)

        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(client.patch.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertEqual(client.patch.call_args.kwargs["params"]["or"],
                         "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)")
        client.delete.assert_not_called()

    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_rejects_repeated_trash_request(self, get_raw_asset):
        get_raw_asset.return_value = {"id": ASSET, "file_name": "voice.webm", "metadata": {"deletion_status": "trashed"}}
        with self.assertRaises(HTTPException) as caught:
            set_media_deletion_status(self.settings, OWNER, ASSET)
        self.assertEqual(caught.exception.status_code, 409)

    @patch("app.services.media_metadata_service.httpx.Client")
    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_metadata_update_loses_race_to_trash_without_reviving_asset(self, get_raw_asset, client_factory):
        get_raw_asset.return_value = {
            "id": ASSET, "file_name": "voice.webm",
            "metadata": {"deletion_status": "active", "tags": ["old"]},
        }
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        client.patch.return_value = response
        client_factory.return_value = client

        with self.assertRaises(HTTPException) as caught:
            update_media_metadata(self.settings, OWNER, ASSET, {"tags": ["new"]})

        self.assertEqual(caught.exception.status_code, 409)
        self.assertEqual(client.patch.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertEqual(
            client.patch.call_args.kwargs["params"]["or"],
            "(metadata->>deletion_status.is.null,metadata->>deletion_status.eq.active)",
        )

    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_rejects_invalid_tags(self, get_raw_asset):
        get_raw_asset.return_value = {"id": ASSET, "file_name": "voice.webm", "metadata": {}}
        with self.assertRaises(HTTPException) as caught:
            update_media_metadata(self.settings, OWNER, ASSET, {"tags": [""]})
        self.assertEqual(caught.exception.status_code, 422)

    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_rejects_path_separators_in_file_name(self, get_raw_asset):
        get_raw_asset.return_value = {"id": ASSET, "file_name": "voice.webm", "metadata": {}}
        with self.assertRaises(HTTPException) as caught:
            update_media_metadata(self.settings, OWNER, ASSET, {"file_name": "../private.webm"})
        self.assertEqual(caught.exception.status_code, 422)

    @patch("app.services.media_metadata_service._load_raw_asset")
    def test_rejects_unknown_category(self, get_raw_asset):
        get_raw_asset.return_value = {"id": ASSET, "file_name": "voice.webm", "metadata": {}}
        with self.assertRaises(HTTPException) as caught:
            update_media_metadata(self.settings, OWNER, ASSET, {"category": "secret"})
        self.assertEqual(caught.exception.status_code, 422)

    def test_rejects_invalid_asset_id(self):
        with self.assertRaises(HTTPException) as caught:
            update_media_metadata(self.settings, OWNER, "not-a-uuid", {})
        self.assertEqual(caught.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
