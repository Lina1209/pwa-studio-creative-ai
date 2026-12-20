import unittest
from unittest.mock import Mock, patch

from app.core.config import Settings
from app.services.kling_video_worker import run_kling_video_worker_once

OWNER = "11111111-1111-4111-8111-111111111111"
JOB = "22222222-2222-4222-8222-222222222222"
LEASE = "33333333-3333-4333-8333-333333333333"
EXTERNAL = "44444444-4444-4444-8444-444444444444"


def enabled_settings():
    return Settings(
        kling_video_enabled=True, kling_api_key="server-only",
        kling_unit_usd_rate="0.01", kling_price_version="verified-v1",
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="server-only-db-key",
    )


def claim():
    return [{"job_id": JOB, "lease_token": LEASE, "request_snapshot": {}, "worker_attempts": 1}]


def job(provider_job_id=None):
    return {
        "id": JOB, "owner_id": OWNER, "idempotency_key": EXTERNAL,
        "provider": "kling", "provider_job_id": provider_job_id, "status": "processing",
        "request_snapshot": {
            "status": "prepared", "owner_id": OWNER,
            "project_id": "55555555-5555-4555-8555-555555555555",
            "brief": {"prompt": "A phoenix", "duration_seconds": 8, "resolution": "720p", "aspect_ratio": "16:9"},
            "character": None, "reference_assets": [],
            "consent": {"rights_confirmed": True, "likeness_consent_confirmed": False, "voice_consent_confirmed": False},
        },
    }


class KlingWorkerTests(unittest.TestCase):

    @patch("app.services.kling_video_worker.httpx.Client")
    def test_claimed_job_query_includes_provider_guard_field(self, client_factory):
        response = Mock()
        response.json.return_value = [job()]
        response.raise_for_status.return_value = None
        client = Mock()
        client.__enter__ = Mock(return_value=client)
        client.__exit__ = Mock(return_value=False)
        client.get.return_value = response
        client_factory.return_value = client

        from app.services.kling_video_worker import _get_claimed_job
        result = _get_claimed_job(enabled_settings(), JOB)

        self.assertEqual(result["provider"], "kling")
        params = client.get.call_args.kwargs["params"]
        self.assertIn("provider", params["select"].split(","))

    @patch("app.services.kling_video_worker._rpc")
    def test_disabled_worker_does_not_claim_jobs(self, rpc):
        result = run_kling_video_worker_once(
            Settings(kling_video_enabled=False), worker_id="worker-1"
        )
        self.assertEqual(result, {"outcome": "disabled", "claimed": False})
        rpc.assert_not_called()

    @patch("app.services.kling_video_worker._rpc")
    def test_empty_queue_returns_without_provider_call(self, rpc):
        rpc.return_value = []
        result = run_kling_video_worker_once(
            enabled_settings(), worker_id="worker-1", provider=object()
        )
        self.assertIsNone(result)

    @patch("app.services.kling_video_worker._rpc")
    @patch("app.services.kling_video_worker._get_claimed_job", return_value=job())
    @patch("app.services.kling_video_worker.build_kling_video_payload")
    def test_reconciles_external_id_before_submit_and_defers_pending_task(
        self, build_payload, get_job, rpc,
    ):
        rpc.side_effect = [claim(), "recorded", "deferred"]
        provider = Mock()
        provider.get_status_by_external_task_id.return_value = None
        provider.submit.return_value = {"provider_job_id": "kling-task-1", "status": "submitted"}
        build_payload.return_value = {
            "contents": [{"type": "prompt", "text": "A phoenix"}],
            "settings": {"duration": 8, "resolution": "720p", "aspect_ratio": "16:9", "dynamic_range": "sdr"},
        }
        result = run_kling_video_worker_once(enabled_settings(), worker_id="worker-1", provider=provider)
        self.assertEqual(result["outcome"], "deferred")
        provider.get_status_by_external_task_id.assert_called_once_with(EXTERNAL)
        provider.submit.assert_called_once()
        self.assertEqual(rpc.call_args_list[1].args[1], "record_kling_video_provider_receipt")
        self.assertEqual(rpc.call_args_list[2].args[1], "defer_kling_video_generation_job")


    @patch("app.services.kling_video_worker._rpc")
    @patch("app.services.kling_video_worker._get_claimed_job", return_value=job())
    def test_recovered_external_task_is_never_submitted_twice(self, get_job, rpc):
        rpc.side_effect = [claim(), "recorded", "deferred"]
        provider = Mock()
        provider.get_status_by_external_task_id.return_value = {
            "provider_job_id": "kling-task-existing", "status": "processing",
            "video_url": None,
        }
        result = run_kling_video_worker_once(
            enabled_settings(), worker_id="worker-1", provider=provider
        )
        self.assertEqual(result["outcome"], "deferred")
        provider.get_status_by_external_task_id.assert_called_once_with(EXTERNAL)
        provider.submit.assert_not_called()

    @patch("app.services.kling_video_worker._rpc")
    @patch("app.services.kling_video_worker._get_claimed_job", return_value=job("kling-task-1"))
    @patch("app.services.kling_video_worker.store_generated_kling_video", return_value={"id": "asset-1"})
    def test_stores_private_result_then_calls_atomic_completion(self, store, get_job, rpc):
        rpc.side_effect = [claim(), [{"outcome": "succeeded", "financial_link_id": "link-1"}]]
        provider = unittest.mock.Mock()
        provider.get_status.return_value = {
            "provider_job_id": "kling-task-1", "status": "succeeded",
            "video_url": "https://p2-kling.klingai.com/result.mp4",
        }
        result = run_kling_video_worker_once(enabled_settings(), worker_id="worker-1", provider=provider)
        self.assertEqual(result["outcome"], "succeeded")
        self.assertEqual(result["media_asset"]["id"], "asset-1")
        store.assert_called_once()
        self.assertEqual(store.call_args.kwargs["project_id"], "55555555-5555-4555-8555-555555555555")
        self.assertEqual(rpc.call_args_list[1].args[1], "complete_kling_video_generation_job")
        self.assertFalse(result["provider_url_exposed"])

    @patch("app.services.kling_video_worker._rpc")
    @patch("app.services.kling_video_worker._get_claimed_job", return_value=job("kling-task-1"))
    def test_failed_provider_task_is_held_for_financial_reconciliation(self, get_job, rpc):
        rpc.side_effect = [claim(), "uncertain"]
        provider = unittest.mock.Mock()
        provider.get_status.return_value = {"provider_job_id": "kling-task-1", "status": "failed"}
        result = run_kling_video_worker_once(enabled_settings(), worker_id="worker-1", provider=provider)
        self.assertEqual(result["outcome"], "uncertain")
        self.assertEqual(rpc.call_args_list[1].args[1], "mark_kling_video_generation_uncertain")


if __name__ == "__main__":
    unittest.main()
