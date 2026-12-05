import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.services import media_library_service as media
from app.services import media_link_service as links
from app.services import media_download_service as downloads


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
PROJECT = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
ASSET = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


def asset_row(owner=OWNER):
    return {
        "id": ASSET,
        "owner_id": owner,
        "project_id": PROJECT,
        "file_name": "scene.webp",
        "file_type": "image/webp",
        "storage_path": f"{owner}/{ASSET}/original.webp",
        "metadata": {"width": 1280},
        "created_at": "2026-12-04T12:00:00+00:00",
        "archived_at": None,
    }


class MediaLibraryReadTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(media.httpx, "request")
    def test_list_is_owner_scoped_and_does_not_expose_storage_path(self, request):
        response = SimpleNamespace(
            content=b"[{}]",
            json=lambda: [asset_row()],
            raise_for_status=lambda: None,
        )
        request.return_value = response

        result = media.list_media_assets(self.settings, OWNER, limit=20, offset=5)

        self.assertEqual(len(result), 1)
        self.assertNotIn("storage_path", result[0])
        self.assertNotIn("owner_id", result[0])
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["limit"], "20")
        self.assertEqual(params["offset"], "5")
        self.assertEqual(params["archived_at"], "is.null")
        self.assertIsNone(result[0]["archived_at"])

    @patch.object(media.httpx, "request")
    def test_archived_listing_filters_only_archived_assets(self, request):
        row = asset_row()
        row["archived_at"] = "2026-12-04T12:00:00+00:00"
        response = SimpleNamespace(content=b"[{}]", json=lambda: [row], raise_for_status=lambda: None)
        request.return_value = response

        result = media.list_media_assets(self.settings, OWNER, archived_only=True)

        self.assertEqual(result[0]["archived_at"], row["archived_at"])
        self.assertEqual(request.call_args.kwargs["params"]["archived_at"], "not.is.null")
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch.object(media.httpx, "request")
    def test_detail_hides_assets_owned_by_another_account(self, request):
        response = SimpleNamespace(
            content=b"[]", json=lambda: [], raise_for_status=lambda: None,
        )
        request.return_value = response

        with self.assertRaises(HTTPException) as error:
            media.get_media_asset(self.settings, OWNER, ASSET)

        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch.object(media.httpx, "request")
    def test_project_filter_requires_project_to_belong_to_current_user(self, request):
        response = SimpleNamespace(
            content=b"[]", json=lambda: [], raise_for_status=lambda: None,
        )
        request.return_value = response

        with self.assertRaises(HTTPException) as error:
            media.list_media_assets(self.settings, OWNER, project_id=PROJECT)

        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(request.call_args.args[1], "https://example.supabase.co/rest/v1/projects")
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")



    @patch.object(media.httpx, "request")
    def test_duplicate_lookup_is_owner_scoped_and_never_exposes_storage_path(self, request):
        digest = "a" * 64
        source = SimpleNamespace(
            content=b"[{}]", json=lambda: [{"id": ASSET, "metadata": {"sha256": digest}}],
            raise_for_status=lambda: None,
        )
        duplicate_row = asset_row()
        duplicate_row["id"] = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
        duplicate_row["metadata"] = {"sha256": digest, "bucket_id": "studio-media"}
        duplicates = SimpleNamespace(
            content=b"[{}]", json=lambda: [duplicate_row], raise_for_status=lambda: None,
        )
        request.side_effect = [source, duplicates]

        result = media.list_exact_duplicate_assets(self.settings, OWNER, ASSET)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], duplicate_row["id"])
        self.assertNotIn("storage_path", result[0])
        self.assertNotIn("bucket_id", result[0]["metadata"])
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["metadata->>sha256"], f"eq.{digest}")
        self.assertEqual(params["id"], f"neq.{ASSET}")

    @patch.object(downloads.httpx, "post")
    @patch.object(downloads.httpx, "get")
    def test_archived_asset_cannot_receive_direct_download_url(self, get, post):
        get.return_value = SimpleNamespace(
            content=b"[{}]",
            json=lambda: [{"id": ASSET, "owner_id": OWNER, "storage_path": f"{OWNER}/{ASSET}/original.webp",
                           "metadata": {"bucket_id": "studio-media"},
                           "archived_at": "2026-12-04T12:00:00Z"}],
            raise_for_status=lambda: None,
        )
        with self.assertRaises(HTTPException) as error:
            downloads.create_media_download_url(self.settings, OWNER, ASSET)
        self.assertEqual(error.exception.status_code, 404)
        post.assert_not_called()

    @patch.object(media.httpx, "request")
    def test_duplicate_lookup_keeps_archive_states_separate(self, request):
        digest = "b" * 64
        source = SimpleNamespace(content=b"[{}]", json=lambda: [{"id": ASSET, "metadata": {"sha256": digest}, "archived_at": "2026-12-04T12:00:00Z"}], raise_for_status=lambda: None)
        duplicates = SimpleNamespace(content=b"[]", json=lambda: [], raise_for_status=lambda: None)
        request.side_effect = [source, duplicates]
        self.assertEqual(media.list_exact_duplicate_assets(self.settings, OWNER, ASSET), [])
        self.assertEqual(request.call_args.kwargs["params"]["archived_at"], "not.is.null")

    @patch.object(media.httpx, "request")
    def test_duplicate_lookup_returns_empty_when_source_has_no_verified_hash(self, request):
        source = SimpleNamespace(
            content=b"[{}]", json=lambda: [{"id": ASSET, "metadata": {"mime_type": "image/png"}}],
            raise_for_status=lambda: None,
        )
        request.return_value = source
        result = media.list_exact_duplicate_assets(self.settings, OWNER, ASSET)
        self.assertEqual(result, [])
        request.assert_called_once()


    @patch.object(media.httpx, "request")
    def test_archive_updates_only_archived_at_and_is_owner_scoped(self, request):
        updated = SimpleNamespace(content=b"[{}]", json=lambda: [{"id": ASSET, "archived_at": "2026-12-04T12:00:00+00:00"}], raise_for_status=lambda: None)
        request.return_value = updated
        result = media.set_media_asset_archived(self.settings, OWNER, ASSET, archived=True)
        self.assertTrue(result["archived"])
        self.assertEqual(request.call_args.args[0], "PATCH")
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertEqual(set(request.call_args.kwargs["json"].keys()), {"archived_at"})
        self.assertEqual(request.call_args.kwargs["headers"]["Prefer"], "return=representation")

    @patch.object(media.httpx, "request")
    def test_restore_sets_only_archived_at_to_null(self, request):
        updated = SimpleNamespace(content=b"[{}]", json=lambda: [{"id": ASSET, "archived_at": None}], raise_for_status=lambda: None)
        request.return_value = updated
        result = media.set_media_asset_archived(self.settings, OWNER, ASSET, archived=False)
        self.assertFalse(result["archived"])
        self.assertIsNone(request.call_args.kwargs["json"]["archived_at"])
        self.assertEqual(set(request.call_args.kwargs["json"].keys()), {"archived_at"})

    @patch.object(media.httpx, "request")
    def test_archive_hides_foreign_asset(self, request):
        missing = SimpleNamespace(content=b"[]", json=lambda: [], raise_for_status=lambda: None)
        request.return_value = missing
        with self.assertRaises(HTTPException) as error:
            media.set_media_asset_archived(self.settings, OWNER, ASSET, archived=True)
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(request.call_count, 2)
        self.assertEqual(request.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch.object(links, "_request")
    @patch.object(media.httpx, "request")
    def test_asset_lifecycle_preserves_workspace_link_through_archive_and_restore(self, request, link_request):
        row = asset_row()
        link = {
            "id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
            "asset_id": ASSET, "project_id": PROJECT, "workspace_key": "mini_cinema",
            "relation_type": "reference", "display_order": 0,
            "metadata": {"label": "Storyboard"}, "created_at": "2026-12-04T12:00:00Z",
        }

        def database_request(method, url, **kwargs):
            params = kwargs.get("params") or {}
            if method == "PATCH":
                row["archived_at"] = kwargs["json"]["archived_at"]
                result = [{"id": ASSET, "archived_at": row["archived_at"]}]
            elif params.get("select") == "id,archived_at":
                result = [{"id": ASSET, "archived_at": row["archived_at"]}]
            elif params.get("archived_at") == "is.null":
                result = [row] if row["archived_at"] is None else []
            elif params.get("archived_at") == "not.is.null":
                result = [row] if row["archived_at"] is not None else []
            else:
                result = []
            return SimpleNamespace(
                content=b"[{}]" if result else b"[]",
                json=lambda result=result: result,
                raise_for_status=lambda: None,
            )

        request.side_effect = database_request
        link_request.return_value = [link]

        links_before = links.list_media_asset_links(self.settings, OWNER, workspace_key="mini_cinema")
        archived = media.set_media_asset_archived(self.settings, OWNER, ASSET, archived=True)
        active_during_archive = media.list_media_assets(self.settings, OWNER)
        archive_view = media.list_media_assets(self.settings, OWNER, archived_only=True)
        links_during_archive = links.list_media_asset_links(self.settings, OWNER, workspace_key="mini_cinema")
        restored = media.set_media_asset_archived(self.settings, OWNER, ASSET, archived=False)
        active_after_restore = media.list_media_assets(self.settings, OWNER)
        links_after_restore = links.list_media_asset_links(self.settings, OWNER, workspace_key="mini_cinema")

        self.assertTrue(archived["archived"])
        self.assertEqual(active_during_archive, [])
        self.assertEqual([item["id"] for item in archive_view], [ASSET])
        self.assertFalse(restored["archived"])
        self.assertEqual([item["id"] for item in active_after_restore], [ASSET])
        self.assertEqual(links_before, links_during_archive)
        self.assertEqual(links_during_archive, links_after_restore)
        self.assertEqual(link_request.call_count, 3)
        self.assertTrue(all(call.args[0] == self.settings for call in link_request.call_args_list))

    def test_public_serializer_allowlists_metadata_and_hides_internal_fields(self):
        row = asset_row()
        row["metadata"] = {
            "mime_type": "image/webp",
            "file_size_bytes": 2048,
            "sha256": "a" * 64,
            "bucket_id": "studio-media",
            "provenance": {"provider": "private-provider"},
            "prompt": "private generation prompt",
        }
        result = media._public_asset(row)
        self.assertEqual(result["metadata"], {
            "mime_type": "image/webp",
            "file_size_bytes": 2048,
            "sha256": "a" * 64,
        })
        self.assertNotIn("bucket_id", result["metadata"])
        self.assertNotIn("provenance", result["metadata"])
        self.assertNotIn("prompt", result["metadata"])

    def test_invalid_asset_id_is_rejected_before_database_request(self):
        with patch.object(media.httpx, "request") as request:
            with self.assertRaises(HTTPException) as error:
                media.get_media_asset(self.settings, OWNER, "not-a-uuid")
        self.assertEqual(error.exception.status_code, 422)
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
