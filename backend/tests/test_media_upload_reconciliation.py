import unittest
from unittest.mock import MagicMock, patch

import httpx

from app.core.config import Settings
from app.services.media_upload_reconciliation import reconcile_stale_media_uploads

OWNER = "11111111-1111-4111-8111-111111111111"
KEY = "recovery-key-0001"
PATH = f"{OWNER}/uploads/recover.png"
LEASE = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"


class MediaUploadRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="sb_secret_test",
        )
        self.operation = {
            "owner_id": OWNER,
            "idempotency_key": KEY,
            "object_path": PATH,
            "file_name": "recover.png",
            "file_type": "image/png",
            "project_id": None,
            "size_bytes": 123,
            "category": "image",
            "lease_token": LEASE,
        }

    @patch("app.services.media_upload_reconciliation._set_upload_state", return_value=True)
    @patch("app.services.media_upload_reconciliation._rpc")
    @patch("app.services.media_upload_reconciliation.httpx.Client")
    def test_existing_metadata_marks_operation_completed(self, client_factory, rpc, set_state):
        rpc.return_value = [self.operation]
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        metadata = MagicMock()
        metadata.raise_for_status.return_value = None
        metadata.json.return_value = [{"id": "asset-existing"}]
        client.get.return_value = metadata
        client_factory.return_value = client

        result = reconcile_stale_media_uploads(self.settings)

        self.assertEqual(result, {"claimed": 1, "completed": 1, "failed": 0, "deferred": 0})
        set_state.assert_called_once_with(
            self.settings, OWNER, KEY, "completed",
            media_asset_id="asset-existing", lease_token=LEASE,
        )
        client.head.assert_not_called()
        client.post.assert_not_called()

    @patch("app.services.media_upload_reconciliation._set_upload_state", return_value=True)
    @patch("app.services.media_upload_reconciliation._rpc")
    @patch("app.services.media_upload_reconciliation.httpx.Client")
    def test_missing_storage_object_marks_operation_failed(self, client_factory, rpc, set_state):
        rpc.return_value = [self.operation]
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        metadata = MagicMock()
        metadata.raise_for_status.return_value = None
        metadata.json.return_value = []
        client.get.return_value = metadata
        head = MagicMock(status_code=404)
        client.head.return_value = head
        client_factory.return_value = client

        result = reconcile_stale_media_uploads(self.settings)

        self.assertEqual(result, {"claimed": 1, "completed": 0, "failed": 1, "deferred": 0})
        set_state.assert_called_once_with(
            self.settings, OWNER, KEY, "failed",
            error_code="storage_object_not_found", lease_token=LEASE,
        )
        client.post.assert_not_called()

    @patch("app.services.media_upload_reconciliation._set_upload_state", return_value=True)
    @patch("app.services.media_upload_reconciliation._rpc")
    @patch("app.services.media_upload_reconciliation.httpx.Client")
    def test_existing_storage_object_gets_metadata_recreated(self, client_factory, rpc, set_state):
        rpc.return_value = [self.operation]
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        metadata = MagicMock()
        metadata.raise_for_status.return_value = None
        metadata.json.return_value = []
        client.get.return_value = metadata
        head = MagicMock(status_code=200)
        head.raise_for_status.return_value = None
        client.head.return_value = head
        inserted = MagicMock()
        inserted.raise_for_status.return_value = None
        inserted.json.return_value = [{"id": "asset-restored"}]
        client.post.return_value = inserted
        client_factory.return_value = client

        result = reconcile_stale_media_uploads(self.settings)

        self.assertEqual(result, {"claimed": 1, "completed": 1, "failed": 0, "deferred": 0})
        payload = client.post.call_args.kwargs["json"]
        self.assertEqual(payload["storage_path"], PATH)
        self.assertEqual(payload["metadata"]["recovered_upload"], True)
        set_state.assert_called_once_with(
            self.settings, OWNER, KEY, "completed",
            media_asset_id="asset-restored", lease_token=LEASE,
        )

    @patch("app.services.media_upload_reconciliation._rpc", side_effect=httpx.ConnectError("offline"))
    def test_claim_failure_is_reported_without_mutating_upload_rows(self, rpc):
        with self.assertRaises(httpx.ConnectError):
            reconcile_stale_media_uploads(self.settings)
        rpc.assert_called_once()


    @patch("app.services.media_upload_reconciliation._rpc")
    @patch("app.services.media_upload_reconciliation.httpx.Client")
    def test_transient_storage_failure_is_deferred_without_marking_failed(self, client_factory, rpc):
        rpc.return_value = [self.operation]
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        metadata = MagicMock()
        metadata.raise_for_status.return_value = None
        metadata.json.return_value = []
        client.get.return_value = metadata
        client.head.side_effect = httpx.ReadTimeout("temporary storage timeout")
        client_factory.return_value = client

        with patch("app.services.media_upload_reconciliation._set_upload_state") as set_state:
            result = reconcile_stale_media_uploads(self.settings)

        self.assertEqual(result, {"claimed": 1, "completed": 0, "failed": 0, "deferred": 1})
        set_state.assert_not_called()
        client.post.assert_not_called()

    def test_missing_server_credentials_fail_closed_before_claiming(self):
        settings = Settings(supabase_url="https://example.supabase.co")
        with patch("app.services.media_upload_reconciliation._rpc") as rpc:
            with self.assertRaisesRegex(RuntimeError, "not configured"):
                reconcile_stale_media_uploads(settings)
        rpc.assert_not_called()



if __name__ == "__main__":
    unittest.main()
