import unittest
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.services.storage_quota_service import (
    finalize_storage_quota,
    mark_storage_object_deleted,
    release_storage_quota,
    reserve_storage_quota,
)


class StorageQuotaServiceTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            app_env="test",
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test_key",
        )
        self.user_id = "00000000-0000-0000-0000-000000000001"
        self.object_path = self.user_id + "/abc123.mp4"

    @patch("app.services.storage_quota_service.httpx.post")
    def test_reservation_uses_service_role_rpc(self, post):
        response = SimpleNamespace(json=lambda: {
            "allowed": True, "reservation_id": "00000000-0000-0000-0000-000000000010"
        })
        response.raise_for_status = lambda: None
        post.return_value = response

        result = reserve_storage_quota(
            self.settings, user_id=self.user_id, bucket_id="studio-media",
            object_path=self.object_path, reserved_bytes=1024, user_quota_bytes=1048576,
        )

        self.assertTrue(result["allowed"])
        self.assertIn("/rpc/reserve_storage_quota", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"]["p_reserved_bytes"], 1024)
        self.assertEqual(post.call_args.kwargs["headers"]["apikey"], "sb_secret_test_key")
        self.assertNotIn("Authorization", post.call_args.kwargs["headers"])

    @patch("app.services.storage_quota_service.httpx.post")
    def test_quota_denial_returns_413(self, post):
        response = SimpleNamespace(json=lambda: {"allowed": False})
        response.raise_for_status = lambda: None
        post.return_value = response
        with self.assertRaises(HTTPException) as raised:
            reserve_storage_quota(
                self.settings, user_id=self.user_id, bucket_id="studio-media",
                object_path=self.object_path, reserved_bytes=1024, user_quota_bytes=512,
            )
        self.assertEqual(raised.exception.status_code, 413)

    @patch("app.services.storage_quota_service.httpx.post")
    def test_invalid_rpc_response_fails_closed(self, post):
        response = SimpleNamespace(json=lambda: {"allowed": "yes"})
        response.raise_for_status = lambda: None
        post.return_value = response
        with self.assertRaises(HTTPException) as raised:
            reserve_storage_quota(
                self.settings, user_id=self.user_id, bucket_id="studio-media",
                object_path=self.object_path, reserved_bytes=1024, user_quota_bytes=2048,
            )
        self.assertEqual(raised.exception.status_code, 503)

    @patch("app.services.storage_quota_service.httpx.post")
    def test_network_failure_fails_closed(self, post):
        post.side_effect = httpx.ConnectError("offline")
        with self.assertRaises(HTTPException) as raised:
            release_storage_quota(self.settings, reservation_id="00000000-0000-0000-0000-000000000010")
        self.assertEqual(raised.exception.status_code, 503)

    @patch("app.services.storage_quota_service.httpx.post")
    def test_finalize_over_limit_requests_cleanup(self, post):
        response = SimpleNamespace(json=lambda: {
            "accepted": False, "reason": "actual_size_exceeds_reservation"
        })
        response.raise_for_status = lambda: None
        post.return_value = response
        result = finalize_storage_quota(
            self.settings, reservation_id="00000000-0000-0000-0000-000000000010",
            actual_bytes=2048,
        )
        self.assertFalse(result["accepted"])
        self.assertTrue(result["cleanup_required"])

    @patch("app.services.storage_quota_service.httpx.post")
    def test_successful_finalize_and_delete_ledger(self, post):
        response = SimpleNamespace(json=lambda: {"accepted": True, "actual_bytes": 512})
        response.raise_for_status = lambda: None
        post.return_value = response
        self.assertTrue(finalize_storage_quota(
            self.settings, reservation_id="00000000-0000-0000-0000-000000000010",
            actual_bytes=512,
        )["accepted"])

        deleted = SimpleNamespace(json=lambda: True)
        deleted.raise_for_status = lambda: None
        post.return_value = deleted
        self.assertTrue(mark_storage_object_deleted(
            self.settings, bucket_id="studio-media", object_path=self.object_path,
        ))

    @patch("app.services.storage_quota_service.httpx.post")
    def test_release_returns_rpc_boolean(self, post):
        response = SimpleNamespace(json=lambda: True)
        response.raise_for_status = lambda: None
        post.return_value = response
        self.assertTrue(release_storage_quota(
            self.settings, reservation_id="00000000-0000-0000-0000-000000000010",
        ))


    def test_missing_configuration_fails_closed_without_network(self):
        settings = Settings(app_env="test")
        with patch("app.services.storage_quota_service.httpx.post") as post:
            with self.assertRaises(HTTPException) as raised:
                reserve_storage_quota(
                    settings, user_id=self.user_id, bucket_id="studio-media",
                    object_path=self.object_path, reserved_bytes=1024, user_quota_bytes=2048,
                )
        self.assertEqual(raised.exception.status_code, 503)
        post.assert_not_called()

    @patch("app.services.storage_quota_service.httpx.post")
    def test_finalize_malformed_response_requires_cleanup(self, post):
        response = SimpleNamespace(json=lambda: {"accepted": "true"})
        response.raise_for_status = lambda: None
        post.return_value = response
        result = finalize_storage_quota(
            self.settings, reservation_id="00000000-0000-0000-0000-000000000010",
            actual_bytes=512,
        )
        self.assertFalse(result["accepted"])
        self.assertTrue(result["cleanup_required"])


if __name__ == "__main__":
    unittest.main()
