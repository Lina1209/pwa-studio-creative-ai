import unittest
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

from app.core.config import Settings
from app.services.generation_media_cleanup_repository import (
    SupabaseGenerationCleanupRepository,
)
from app.services.generation_media_cleanup_worker import ClaimedGenerationCleanup

OWNER = "11111111-1111-4111-8111-111111111111"
JOB = "22222222-2222-4222-8222-222222222222"
TOKEN = "33333333-3333-4333-8333-333333333333"
PATH = f"{OWNER}/generated/44444444-4444-4444-8444-444444444444.png"


class GenerationCleanupRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-secret",
        )
        self.repository = SupabaseGenerationCleanupRepository(self.settings)

    @patch("app.services.generation_media_cleanup_repository.httpx.Client")
    def test_claim_uses_server_credentials_and_parses_bounded_rows(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [{
            "cleanup_job_id": JOB,
            "owner_id": OWNER,
            "object_path": PATH,
            "reason_code": "media_record_failed",
            "attempt_count": 2,
            "lease_token": TOKEN,
            "lease_expires_at": "2026-11-30T13:00:00Z",
        }]
        client.post.return_value = response
        factory.return_value = client

        claims = self.repository.claim_batch(
            worker_id=" cleanup-worker ", batch_size=5, lease_seconds=120,
        )

        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0].owner_id.hex, OWNER.replace("-", ""))
        self.assertEqual(claims[0].object_path, PATH)
        factory.assert_called_once()
        self.assertFalse(factory.call_args.kwargs["follow_redirects"])
        call = client.post.call_args
        self.assertEqual(call.args[0], "https://example.supabase.co/rest/v1/rpc/claim_generation_media_cleanup_jobs")
        self.assertEqual(call.kwargs["headers"]["apikey"], "server-only-test-secret")
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer server-only-test-secret")
        self.assertEqual(call.kwargs["json"]["p_batch_size"], 5)
        self.assertNotIn("server-only-test-secret", repr(claims))

    @patch("app.services.generation_media_cleanup_repository.httpx.Client")
    def test_reference_check_is_owner_scoped_and_selects_no_storage_path(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.get.return_value = MagicMock(
            json=MagicMock(return_value=[{"id": "55555555-5555-4555-8555-555555555555", "owner_id": OWNER}])
        )
        factory.return_value = client
        claim = ClaimedGenerationCleanup(
            cleanup_job_id=uuid4(), owner_id=UUID(OWNER), object_path=PATH,
            reason_code="media_record_failed", attempt_count=1, lease_token=uuid4(),
        )

        self.assertTrue(self.repository.is_referenced(claim))
        call = client.get.call_args
        self.assertEqual(call.args[0], "https://example.supabase.co/rest/v1/media_assets")
        self.assertEqual(call.kwargs["params"]["owner_id"], "eq." + OWNER)
        self.assertEqual(call.kwargs["params"]["storage_path"], "eq." + PATH)
        self.assertEqual(call.kwargs["params"]["select"], "id,owner_id")
        self.assertFalse(factory.call_args.kwargs["follow_redirects"])

    @patch("app.services.generation_media_cleanup_repository.httpx.Client")
    def test_reference_check_fails_closed_on_malformed_response(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.get.return_value = MagicMock(json=MagicMock(return_value=[{"id": "bad", "owner_id": OWNER}]))
        factory.return_value = client
        claim = ClaimedGenerationCleanup(
            cleanup_job_id=uuid4(), owner_id=UUID(OWNER), object_path=PATH,
            reason_code="media_record_failed", attempt_count=1, lease_token=uuid4(),
        )

        with self.assertRaises(RuntimeError) as caught:
            self.repository.is_referenced(claim)
        self.assertEqual(str(caught.exception), "generation_cleanup_reference_response_invalid")

    @patch("app.services.generation_media_cleanup_repository.httpx.Client")
    def test_complete_and_fail_send_only_claim_identity_and_safe_outcome(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.post.side_effect = [
            MagicMock(json=MagicMock(return_value=True)),
            MagicMock(json=MagicMock(return_value="retry")),
        ]
        factory.return_value = client
        claim = ClaimedGenerationCleanup(
            cleanup_job_id=uuid4(), owner_id=uuid4(), object_path=PATH,
            reason_code="media_record_failed", attempt_count=1, lease_token=uuid4(),
        )

        self.assertTrue(self.repository.complete(claim))
        self.assertEqual(self.repository.fail(
            claim, error_code="storage_timeout", retryable=True, retry_after_seconds=30,
        ), "retry")
        self.assertEqual(client.post.call_count, 2)
        self.assertEqual(
            client.post.call_args_list[1].kwargs["json"]["p_retry_after_seconds"], 30,
        )

    @patch("app.services.generation_media_cleanup_repository.httpx.Client")
    def test_invalid_claim_response_fails_closed(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        response = MagicMock()
        response.json.return_value = [{
            "cleanup_job_id": JOB, "owner_id": OWNER, "object_path": "../escape",
            "reason_code": "media_record_failed", "attempt_count": True,
            "lease_token": TOKEN,
        }]
        client.post.return_value = response
        factory.return_value = client

        with self.assertRaises(RuntimeError) as caught:
            self.repository.claim_batch(worker_id="worker", batch_size=1, lease_seconds=60)
        self.assertEqual(str(caught.exception), "generation_cleanup_claim_response_invalid")

    @patch("app.services.generation_media_cleanup_repository.httpx.Client")
    def test_upstream_error_body_and_credentials_are_not_exposed(self, factory):
        import httpx

        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        request = httpx.Request("POST", "https://example.supabase.co/rest/v1/rpc/claim")
        response = httpx.Response(503, request=request, text="sensitive-token-and-path")
        client.post.return_value.raise_for_status.side_effect = httpx.HTTPStatusError(
            "sensitive-token-and-path", request=request, response=response,
        )
        factory.return_value = client

        with self.assertRaises(RuntimeError) as caught:
            self.repository.claim_batch(worker_id="worker", batch_size=1, lease_seconds=60)
        self.assertEqual(str(caught.exception), "generation_cleanup_repository_unavailable")
        self.assertNotIn("sensitive-token", str(caught.exception))

    def test_invalid_configuration_and_claim_limits_are_rejected_before_network(self):
        empty = SupabaseGenerationCleanupRepository(Settings())
        with self.assertRaises(RuntimeError):
            empty.claim_batch(worker_id="worker", batch_size=1, lease_seconds=60)
        with patch("app.services.generation_media_cleanup_repository.httpx.Client") as factory:
            with self.assertRaises(ValueError):
                self.repository.claim_batch(worker_id="worker", batch_size=21, lease_seconds=60)
            factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
