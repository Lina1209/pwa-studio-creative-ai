import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services import media_reconciliation_service as reconciliation


OWNER = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
ASSET = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"


class MediaReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )

    @patch.object(reconciliation.httpx, "get")
    @patch.object(reconciliation.httpx, "post")
    def test_reports_orphans_and_missing_rows_without_exposing_paths(self, post, get):
        post.return_value = SimpleNamespace(
            json=lambda: [
                {"name": "orphan.png", "id": "storage-object-1"},
                {"name": "orphan.jpg", "id": "storage-object-3"},
                {"name": "registered.png", "id": "storage-object-2"},
            ],
            raise_for_status=lambda: None,
        )
        get.return_value = SimpleNamespace(
            json=lambda: [
                {
                    "id": ASSET, "file_name": "cover.png",
                    "storage_path": f"{OWNER}/registered.png",
                },
                {
                    "id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                    "file_name": "missing.png",
                    "storage_path": f"{OWNER}/missing.png",
                },
            ],
            raise_for_status=lambda: None,
        )

        result = reconciliation.reconcile_owned_media(self.settings, OWNER)

        self.assertTrue(result["scan_complete"])
        self.assertEqual(result["storage_objects_scanned"], 3)
        self.assertEqual(result["database_assets_scanned"], 2)
        self.assertEqual(len(result["orphaned_storage_objects"]), 2)
        opaque_ids = [item["object_id"] for item in result["orphaned_storage_objects"]]
        self.assertEqual(len(set(opaque_ids)), 2)
        self.assertTrue(all(len(value) == 20 for value in opaque_ids))
        self.assertEqual(result["assets_missing_storage_objects"], [
            {
                "asset_id": "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                "file_name": "missing.png",
            }
        ])
        self.assertEqual(result["automatic_changes"], 0)
        self.assertNotIn("storage_path", str(result))
        self.assertEqual(post.call_args.args[0],
                         "https://example.supabase.co/storage/v1/object/list/studio-media")
        self.assertEqual(post.call_args.kwargs["json"]["prefix"], f"{OWNER}/")
        self.assertEqual(get.call_args.kwargs["params"]["owner_id"], f"eq.{OWNER}")

    @patch.object(reconciliation.httpx, "get")
    @patch.object(reconciliation.httpx, "post")
    def test_does_not_report_candidates_when_storage_scan_is_truncated(self, post, get):
        full_page = [{"name": f"file-{index}.png", "id": str(index)}
                     for index in range(reconciliation.PAGE_SIZE)]
        post.return_value = SimpleNamespace(json=lambda: full_page, raise_for_status=lambda: None)
        get.return_value = SimpleNamespace(json=lambda: [], raise_for_status=lambda: None)

        result = reconciliation.reconcile_owned_media(self.settings, OWNER)

        self.assertFalse(result["scan_complete"])
        self.assertEqual(result["orphaned_storage_objects"], [])
        self.assertEqual(result["assets_missing_storage_objects"], [])
        self.assertEqual(result["automatic_changes"], 0)

    def test_rejects_invalid_owner_uuid(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            reconciliation.reconcile_owned_media(self.settings, "not-a-uuid")


if __name__ == "__main__":
    unittest.main()
