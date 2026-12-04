import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.services import media_link_service as links

OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
ASSET = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
LINK = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
PROJECT = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"


def link_row():
    return {
        "id": LINK, "owner_id": OWNER, "asset_id": ASSET, "project_id": PROJECT,
        "workspace_key": "mini_cinema", "relation_type": "reference",
        "display_order": 0, "metadata": {"label": "Storyboard", "private_prompt": "hidden"},
        "created_at": "2026-12-04T12:00:00Z",
    }


class MediaAssetLinkTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(links, "_asset_owner_lookup", return_value=[{"id": ASSET}])
    @patch.object(links, "_find_equivalent_link", return_value=[])
    @patch.object(links.httpx, "request")
    def test_create_link_is_owner_scoped_and_redacts_metadata(self, request, find_existing, owner_lookup):
        response = SimpleNamespace(
            content=b"[{}]", json=lambda: [link_row()], raise_for_status=lambda: None,
        )
        request.return_value = response
        result = links.create_media_asset_link(
            self.settings, OWNER, asset_id=ASSET, workspace_key="mini_cinema",
            relation_type="reference", metadata={"label": "Storyboard", "private_prompt": "secret"},
        )
        self.assertEqual(result["asset_id"], ASSET)
        self.assertEqual(result["metadata"], {"label": "Storyboard"})
        self.assertNotIn("owner_id", result)
        payload = request.call_args.kwargs["json"]
        self.assertEqual(payload["owner_id"], OWNER)
        self.assertEqual(payload["asset_id"], ASSET)
        self.assertEqual(payload["metadata"], {"label": "Storyboard"})
        owner_lookup.assert_called_once_with(self.settings, OWNER, ASSET)

    @patch.object(links, "_asset_owner_lookup", return_value=[{"id": ASSET}])
    @patch.object(links, "_ensure_owned_project")
    @patch.object(links, "_find_equivalent_link", return_value=[])
    @patch.object(links, "_request")
    def test_character_reference_link_accepts_project_and_character_note(self, request, find_existing, ensure_project, owner_lookup):
        row = link_row()
        row.update({"workspace_key": "character_studio", "metadata": {"label": "Portrait", "note": "character:character-123"}})
        request.return_value = [row]
        result = links.create_media_asset_link(
            self.settings, OWNER, asset_id=ASSET, project_id=PROJECT,
            workspace_key="character_studio", relation_type="reference",
            metadata={"label": "Portrait", "note": "character:character-123"},
        )
        payload = request.call_args.kwargs["json"]
        self.assertEqual(payload["workspace_key"], "character_studio")
        self.assertEqual(payload["project_id"], PROJECT)
        self.assertEqual(payload["metadata"]["note"], "character:character-123")
        self.assertEqual(result["metadata"]["note"], "character:character-123")
        ensure_project.assert_called_once_with(self.settings, OWNER, PROJECT)

    @patch.object(links, "_asset_owner_lookup", return_value=[{"id": ASSET}])
    @patch.object(links, "_ensure_owned_project")
    @patch.object(links, "_request", return_value=[link_row()])
    def test_equivalent_link_request_returns_existing_row(self, request, ensure_project, owner_lookup):
        result = links.create_media_asset_link(
            self.settings, OWNER, asset_id=ASSET, project_id=PROJECT,
            workspace_key="mini_cinema", relation_type="reference",
        )
        self.assertEqual(result["id"], LINK)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[1], "GET")

    @patch.object(links, "_asset_owner_lookup", return_value=[{"id": ASSET}])
    @patch.object(links, "_ensure_owned_project")
    @patch.object(links, "_request", side_effect=[[], HTTPException(status_code=409, detail="conflict"), [link_row()]])
    def test_unique_conflict_reads_back_existing_link(self, request, ensure_project, owner_lookup):
        result = links.create_media_asset_link(
            self.settings, OWNER, asset_id=ASSET, project_id=PROJECT,
            workspace_key="mini_cinema", relation_type="reference",
        )
        self.assertEqual(result["id"], LINK)
        self.assertEqual(request.call_count, 3)

    @patch.object(links, "_asset_owner_lookup", return_value=[])
    @patch.object(links.httpx, "request")
    def test_cannot_link_asset_owned_by_another_account(self, request, owner_lookup):
        with self.assertRaises(HTTPException) as error:
            links.create_media_asset_link(
                self.settings, OWNER, asset_id=ASSET,
                workspace_key="mini_cinema", relation_type="reference",
            )
        self.assertEqual(error.exception.status_code, 404)
        request.assert_not_called()

    @patch.object(links.httpx, "request")
    def test_list_links_always_filters_by_owner_and_workspace(self, request):
        request.return_value = SimpleNamespace(
            content=b"[{}]", json=lambda: [link_row()], raise_for_status=lambda: None,
        )
        result = links.list_media_asset_links(
            self.settings, OWNER, workspace_key="mini_cinema", limit=25,
        )
        self.assertEqual(len(result), 1)
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["workspace_key"], "eq.mini_cinema")
        self.assertEqual(params["limit"], "25")
        self.assertEqual(params["media_assets.archived_at"], "is.null")
        self.assertIn("media_assets!inner(archived_at)", params["select"])

    @patch.object(links.httpx, "request")
    def test_archived_links_can_be_requested_only_explicitly(self, request):
        request.return_value = SimpleNamespace(
            content=b"[{}]", json=lambda: [link_row()], raise_for_status=lambda: None,
        )
        links.list_media_asset_links(
            self.settings, OWNER, workspace_key="mini_cinema", include_archived=True,
        )
        params = request.call_args.kwargs["params"]
        self.assertNotIn("media_assets.archived_at", params)
        self.assertIn("media_assets!inner(archived_at)", params["select"])

    @patch.object(links, "_ensure_owned_project")
    @patch.object(links.httpx, "request")
    def test_list_character_references_filters_by_workspace_project_and_owner(self, request, ensure_project):
        request.return_value = SimpleNamespace(
            content=b"[]", json=lambda: [], raise_for_status=lambda: None,
        )
        links.list_media_asset_links(
            self.settings, OWNER, workspace_key="character_studio", project_id=PROJECT,
        )
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["workspace_key"], "eq.character_studio")
        self.assertEqual(params["project_id"], f"eq.{PROJECT}")
        ensure_project.assert_called_once_with(self.settings, OWNER, PROJECT)

    @patch.object(links.httpx, "get")
    def test_cannot_create_new_workspace_link_to_archived_asset(self, get):
        get.return_value = SimpleNamespace(
            content=b"[]", json=lambda: [], raise_for_status=lambda: None,
        )
        with patch.object(links.httpx, "request") as request:
            with self.assertRaises(HTTPException) as error:
                links.create_media_asset_link(
                    self.settings, OWNER, asset_id=ASSET,
                    workspace_key="mini_cinema", relation_type="reference",
                )
        self.assertEqual(error.exception.status_code, 404)
        self.assertEqual(get.call_args.kwargs["params"]["archived_at"], "is.null")
        request.assert_not_called()

    @patch.object(links.httpx, "request")
    def test_unlink_deletes_only_link_row(self, request):
        request.return_value = SimpleNamespace(
            content=b"[{}]", json=lambda: [{"id": LINK}], raise_for_status=lambda: None,
        )
        result = links.delete_media_asset_link(self.settings, OWNER, LINK)
        self.assertEqual(result, {"id": LINK, "unlinked": True})
        params = request.call_args.kwargs["params"]
        self.assertEqual(params["owner_id"], f"eq.{OWNER}")
        self.assertEqual(params["id"], f"eq.{LINK}")
        self.assertEqual(request.call_args.args[0], "DELETE")

    def test_invalid_workspace_rejected_before_database_request(self):
        with patch.object(links.httpx, "request") as request:
            with self.assertRaises(HTTPException) as error:
                links.list_media_asset_links(self.settings, OWNER, workspace_key="not-a-workspace")
        self.assertEqual(error.exception.status_code, 422)
        request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
