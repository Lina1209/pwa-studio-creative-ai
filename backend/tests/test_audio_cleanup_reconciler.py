import unittest
from datetime import datetime, timedelta, timezone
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
        self.lease_token = "00000000-0000-0000-0000-000000000099"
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
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return self.lease_token
            if method == "POST" and path == "rpc/finalize_generation_worker_cleanup":
                return True
            if method == "POST" and path == "rpc/release_generation_worker_lease":
                return True
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {"Authorization": "Bearer test"},
        )
        self.assertEqual(stats["completed"], 1)
        self.assertEqual(stats["pending"], 0)
        self.assertEqual(stats["lease_conflict"], 0)
        self.assertEqual(stats["lease_release_failed"], 0)
        get_calls = [call for call in calls if call[0] == "GET"]
        self.assertEqual(len(get_calls), 5)  # backlog metrics + due/legacy × exhausted false/null
        query_params = [call[2]["params"] for call in get_calls]
        self.assertTrue(any(str(params.get("settings->storage_cleanup->>next_retry_at", "")).startswith("lte.")
                            and params.get("settings->storage_cleanup->>exhausted") == "neq.true"
                            for params in query_params))
        self.assertTrue(any(params.get("settings->storage_cleanup->>next_retry_at") == "is.null"
                            and params.get("settings->storage_cleanup->>exhausted") == "is.null"
                            for params in query_params))
        delete_call = next(c for c in calls if c[0] == "DELETE")
        self.assertEqual(delete_call[1], "media_assets")
        self.assertEqual(delete_call[2]["params"]["id"], f"eq.{ASSET}")
        patch = next(c for c in calls if c[0] == "PATCH")[2]["json_body"]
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
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return self.lease_token
            if method == "POST" and path == "rpc/finalize_generation_worker_cleanup":
                return True
            if method == "POST" and path == "rpc/release_generation_worker_lease":
                return True
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
        )
        self.assertEqual(stats["pending"], 1)
        marker = next(c for c in calls if c[1] == "rpc/finalize_generation_worker_cleanup")[2]["json_body"]["p_cleanup_marker"]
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
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return self.lease_token
            if method == "POST" and path == "rpc/finalize_generation_worker_cleanup":
                return True
            if method == "POST" and path == "rpc/release_generation_worker_lease":
                return True
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
        )
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(StorageClient.instances, [])
        marker = next(c for c in calls if c[1] == "rpc/finalize_generation_worker_cleanup")[2]["json_body"]["p_cleanup_marker"]
        self.assertEqual(marker["last_error"], ["object:invalid_path"])

    def test_final_marker_finalize_failure_propagates_for_idempotent_retry(self):
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return self.lease_token
            if method == "POST" and path == "rpc/finalize_generation_worker_cleanup":
                return True
            if method == "POST" and path == "rpc/release_generation_worker_lease":
                return True
            if method == "POST" and path == "rpc/finalize_generation_worker_cleanup":
                raise RuntimeError("database unavailable")
            return None

        with self.assertRaisesRegex(RuntimeError, "database unavailable"):
            reconcile_audio_cleanup_markers(
                self.settings, rest_call=rest, storage_client_factory=StorageClient,
                headers_factory=lambda _settings: {},
            )

        # The reconciler must not report completion when its token-fenced
        # finalizer failed. The source row remains eligible for a later retry.
        self.assertEqual(len([call for call in calls if call[1] == "rpc/finalize_generation_worker_cleanup"]), 1)
        self.assertEqual(len(StorageClient.instances[0].deletes), 1)

    def test_live_lease_conflict_skips_all_cleanup_side_effects(self):
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return None
            return True

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
        )
        self.assertEqual(stats["lease_conflict"], 1)
        self.assertEqual(stats["completed"], 0)
        self.assertEqual(StorageClient.instances, [])
        self.assertFalse(any(method in {"DELETE", "PATCH"} for method, _, _ in calls))
        self.assertFalse(any(path == "rpc/finalize_generation_worker_cleanup" for _, path, _ in calls))
        self.assertFalse(any(path == "rpc/release_generation_worker_lease" for _, path, _ in calls))

    def test_acquires_and_releases_lease_around_fenced_finalization(self):
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return self.lease_token
            if method == "POST" and path == "rpc/finalize_generation_worker_cleanup":
                return True
            if method == "POST" and path == "rpc/release_generation_worker_lease":
                return True
            return None

        reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {},
        )
        acquire_index = next(i for i, call in enumerate(calls) if call[1] == "rpc/acquire_generation_worker_lease")
        finalize_index = next(i for i, call in enumerate(calls) if call[1] == "rpc/finalize_generation_worker_cleanup")
        release_index = next(i for i, call in enumerate(calls) if call[1] == "rpc/release_generation_worker_lease")
        self.assertLess(acquire_index, finalize_index)
        self.assertLess(finalize_index, release_index)
        finalize_body = calls[finalize_index][2]["json_body"]
        self.assertEqual(finalize_body["p_lease_token"], self.lease_token)
        self.assertIn("p_cleanup_marker", finalize_body)
        release_body = calls[release_index][2]["json_body"]
        self.assertEqual(release_body["p_lease_token"], self.lease_token)

    def test_failure_sets_exponential_backoff_and_sanitized_metrics(self):
        StorageClient.response = DeleteResponse(500)
        self.job["settings"]["storage_cleanup"]["attempt_count"] = 2
        now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return self.lease_token
            if method == "POST" and path == "rpc/finalize_generation_worker_cleanup":
                return True
            if method == "POST" and path == "rpc/release_generation_worker_lease":
                return True
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {}, now=now,
        )
        marker = next(call for call in calls if call[1] == "rpc/finalize_generation_worker_cleanup")[2]["json_body"]["p_cleanup_marker"]
        retry_at = datetime.fromisoformat(marker["next_retry_at"])
        self.assertEqual(retry_at, now + timedelta(seconds=120))
        self.assertEqual(marker["attempt_count"], 3)
        self.assertFalse(marker["exhausted"])
        self.assertEqual(marker["last_error"], ["object:RuntimeError"])
        self.assertEqual(stats["object_failures"], 1)
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(stats["oldest_pending_age_seconds"], 0)

    def test_retry_ceiling_marks_job_exhausted_and_emits_sanitized_alert(self):
        StorageClient.response = DeleteResponse(500)
        self.job["settings"]["storage_cleanup"]["attempt_count"] = 7
        now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return self.lease_token
            if method == "POST" and path == "rpc/finalize_generation_worker_cleanup":
                return True
            if method == "POST" and path == "rpc/release_generation_worker_lease":
                return True
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {}, now=now,
        )
        marker = next(call for call in calls if call[1] == "rpc/finalize_generation_worker_cleanup")[2]["json_body"]["p_cleanup_marker"]
        self.assertEqual(marker["attempt_count"], 8)
        self.assertTrue(marker["required"])
        self.assertTrue(marker["exhausted"])
        self.assertIsNone(marker["next_retry_at"])
        self.assertEqual(stats["exhausted"], 1)
        self.assertIn("AUDIO_CLEANUP_RETRIES_EXHAUSTED", stats["alert_codes"])

    def test_future_retry_is_deferred_without_acquiring_lease(self):
        now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
        self.job["settings"]["storage_cleanup"]["next_retry_at"] = (
            now + timedelta(minutes=10)
        ).isoformat()
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {}, now=now,
        )
        self.assertEqual(stats["retry_deferred"], 1)
        self.assertFalse(any(path == "rpc/acquire_generation_worker_lease" for _, path, _ in calls))
        self.assertFalse(any(method in {"DELETE", "PATCH"} for method, _, _ in calls))
        self.assertEqual(StorageClient.instances, [])

    def test_oldest_pending_age_alert_uses_sampled_backlog(self):
        now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
        self.job["created_at"] = (now - timedelta(hours=2)).isoformat()
        self.job["settings"]["storage_cleanup"]["first_failed_at"] = self.job["created_at"]
        calls = []

        def rest(_settings, method, path, **kwargs):
            calls.append((method, path, kwargs))
            if method == "GET":
                return [self.job]
            if method == "POST" and path == "rpc/acquire_generation_worker_lease":
                return None
            return None

        stats = reconcile_audio_cleanup_markers(
            self.settings, rest_call=rest, storage_client_factory=StorageClient,
            headers_factory=lambda _settings: {}, now=now,
        )
        self.assertEqual(stats["oldest_pending_age_seconds"], 7200)
        self.assertIn("AUDIO_CLEANUP_PENDING_OVER_1H", stats["alert_codes"])

    def test_bounds_batch_size(self):
        with self.assertRaises(ValueError):
            reconcile_audio_cleanup_markers(
                self.settings, rest_call=Mock(), storage_client_factory=StorageClient,
                headers_factory=lambda _settings: {}, batch_size=101,
            )


if __name__ == "__main__":
    unittest.main()
