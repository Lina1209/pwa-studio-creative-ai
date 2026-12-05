import unittest
from unittest.mock import Mock

from app.core.config import Settings
from app.services.audio_cleanup_reconciler import reconcile_audio_cleanup_markers

OWNER = "00000000-0000-0000-0000-000000000001"
JOB = "00000000-0000-0000-0000-000000000002"
ASSET = "00000000-0000-0000-0000-000000000003"


class DeleteResponse:
    def __init__(self, status_code=200):
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("storage delete failed")


class StorageClient:
    response = DeleteResponse()
    instances = []

    def __init__(self, *args, **kwargs):
        self.deletes = []
        type(self).instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def delete(self, url, **kwargs):
        self.deletes.append(url)
        return type(self).response


class AudioCleanupReconcilerTests(unittest.TestCase):
    def setUp(self):
        StorageClient.instances.clear()
        StorageClient.response = DeleteResponse()
        self.settings = Settings(supabase_url="https://example.supabase.co",
                                 supabase_service_role_key="test-role")
        self.job = {
            "id": JOB, "owner_id": OWNER, "kind": "music",
            "settings": {"provider": "lyria", "storage_cleanup": {
                "required": True, "bucket_id": "studio-media",
                "object_path": f"{OWNER}/music/result.mp3",
                "media_asset_id": ASSET,
                "metadata_cleanup_pending": True, "object_cleanup_pending": True,
                "attempt_count": 1,
            }},
        }

    def test_retries_metadata_and_storage_then_marks_complete(self):
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {"Authorization": "Bearer test"},
        )
        self.assertEqual(stats, {"scanned": 1, "completed": 1, "pending": 0, "skipped": 0})
        delete_call = next(c for c in calls if c[0] == "DELETE")
        self.assertEqual(delete_call[1], "media_assets")
        self.assertEqual(delete_call[2]["params"]["id"], f"eq.{ASSET}")
        self.assertEqual(delete_call[2]["params"]["owner_id"], f"eq.{OWNER}")
        get_call = next(c for c in calls if c[0] == "GET")
        self.assertEqual(get_call[1], "generation_jobs")
        self.assertEqual(get_call[2]["params"]["settings->storage_cleanup->>required"], "eq.true")
        self.assertEqual(get_call[2]["params"]["limit"], "25")
        self.assertEqual(get_call[2]["params"]["order"], "updated_at.asc")
        patch_call = next(c for c in calls if c[0] == "PATCH")
        self.assertEqual(patch_call[1], "generation_jobs")
        self.assertEqual(patch_call[2]["params"]["id"], f"eq.{JOB}")
        self.assertEqual(patch_call[2]["params"]["owner_id"], f"eq.{OWNER}")
        patch = patch_call[2]["json_body"]
        self.assertEqual(patch["settings"]["provider"], "lyria")
        marker = patch["settings"]["storage_cleanup"]
        self.assertFalse(marker["required"])
        self.assertFalse(marker["metadata_cleanup_pending"])
        self.assertFalse(marker["object_cleanup_pending"])
        self.assertIn("completed_at", marker)
        self.assertEqual(len(StorageClient.instances[0].deletes), 1)

    def test_storage_failure_keeps_only_object_pending(self):
        StorageClient.response = DeleteResponse(500)
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
        )
        self.assertEqual(stats["pending"], 1)
        marker = next(c for c in calls if c[0] == "PATCH")[2]["json_body"]["settings"]["storage_cleanup"]
        self.assertTrue(marker["required"])
        self.assertFalse(marker["metadata_cleanup_pending"])
        self.assertTrue(marker["object_cleanup_pending"])
        self.assertEqual(marker["last_error"], ["object:RuntimeError"])

    def test_rejects_path_outside_owner_and_kind_prefix(self):
        self.job["settings"]["storage_cleanup"]["object_path"] = "other-owner/music/file.mp3"
        self.job["settings"]["storage_cleanup"]["metadata_cleanup_pending"] = False
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
        )
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(StorageClient.instances, [])
        marker = next(c for c in calls if c[0] == "PATCH")[2]["json_body"]["settings"]["storage_cleanup"]
        self.assertEqual(marker["last_error"], ["object:invalid_path"])

    def test_final_marker_patch_failure_propagates_for_idempotent_retry(self):
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            if method == "PATCH":
                raise RuntimeError("database unavailable")
            return None

        with self.assertRaisesRegex(RuntimeError, "database unavailable"):
            reconcile_audio_cleanup_markers(
                self.settings, rest_call=rest, storage_client_factory=StorageClient,
                headers_factory=lambda _settings: {},
            )

        # The reconciler must not report completion when its durable marker
        # update failed. The source row remains eligible for a later retry.
        self.assertEqual(len([call for call in calls if call[0] == "PATCH"]), 1)
        self.assertEqual(len(StorageClient.instances[0].deletes), 1)

    def test_already_absent_metadata_and_storage_object_are_idempotent_success(self):
        # PostgREST DELETE of a missing owner-scoped row returns a successful
        # empty response; Storage reports an absent object with HTTP 404.
        StorageClient.response = DeleteResponse(404)
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            if method == "DELETE" and path == "media_assets":
                return None
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
        )

        self.assertEqual(stats, {"scanned": 1, "completed": 1, "pending": 0, "skipped": 0})
        marker = next(c for c in calls if c[0] == "PATCH")[2]["json_body"]["settings"]["storage_cleanup"]
        self.assertFalse(marker["required"])
        self.assertFalse(marker["metadata_cleanup_pending"])
        self.assertFalse(marker["object_cleanup_pending"])
        self.assertEqual(marker["last_error"], [])
        self.assertEqual(len(StorageClient.instances[0].deletes), 1)

    def test_missing_asset_id_stays_pending_without_unscoped_metadata_delete(self):
        self.job["settings"]["storage_cleanup"]["media_asset_id"] = None
        self.job["settings"]["storage_cleanup"]["object_cleanup_pending"] = False
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
        )

        self.assertEqual(stats["pending"], 1)
        self.assertFalse(any(c[0] == "DELETE" and c[1] == "media_assets" for c in calls))
        marker = next(c for c in calls if c[0] == "PATCH")[2]["json_body"]["settings"]["storage_cleanup"]
        self.assertTrue(marker["required"])
        self.assertTrue(marker["metadata_cleanup_pending"])
        self.assertEqual(marker["last_error"], ["metadata:missing_asset_id"])

    def test_bounds_batch_size(self):
        with self.assertRaises(ValueError):
            reconcile_audio_cleanup_markers(
                self.settings, rest_call=Mock(), storage_client_factory=StorageClient,
                headers_factory=lambda _settings: {}, batch_size=101,
            )


if __name__ == "__main__":
    unittest.main()
