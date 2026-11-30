import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch
from uuid import UUID, uuid4

import httpx

from app.core.config import Settings
from app.services.generation_media_ingestion import (
    CommitOutcomeUnknown,
    CommitRejected,
    GenerationJobBinding,
    IngestedAsset,
    WorkerLeaseLost,
)
from app.services.generation_media_repository import (
    GenerationMediaRepositoryError,
    SupabaseGenerationIngestionRepository,
)

OWNER = UUID("11111111-1111-4111-8111-111111111111")
PROJECT = UUID("22222222-2222-4222-8222-222222222222")
JOB = UUID("33333333-3333-4333-8333-333333333333")
LEASE = UUID("44444444-4444-4444-8444-444444444444")
ASSET = UUID("55555555-5555-4555-8555-555555555555")
OBJECT = UUID("66666666-6666-4666-8666-666666666666")
PATH = f"{OWNER}/generated/{OBJECT}.png"
SHA = "a" * 64


def _response(payload, status=200):
    response = MagicMock()
    response.status_code = status
    response.json.return_value = payload
    response.raise_for_status.return_value = None
    return response


def _lease_row(expiry=None):
    return {
        "id": str(JOB),
        "user_id": str(OWNER),
        "project_id": str(PROJECT),
        "attempt_count": 2,
        "lease_token": str(LEASE),
        "status": "running",
        "lease_expires_at": (expiry or datetime.now(timezone.utc) + timedelta(minutes=2)).isoformat(),
    }


def _asset_row(created=True, owner=OWNER, project=PROJECT):
    return [{
        "asset_id": str(ASSET),
        "owner_id": str(owner),
        "project_id": str(project) if project else None,
        "file_name": f"generated-{str(JOB)[:8]}.png",
        "file_type": "image/png",
        "created_at": "2026-11-30T12:00:00+00:00",
        "metadata": {
            "source": "generation",
            "generation_job_id": str(JOB),
            "job_attempt": 2,
            "sha256": SHA,
            "size_bytes": 128,
            "category": "image",
            "moderation_status": "pending",
            "schema_version": 1,
        },
        "created": created,
    }]


class GenerationMediaRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://pwa-test.supabase.co",
            supabase_service_role_key="server-only-test-secret",
        )
        self.repo = SupabaseGenerationIngestionRepository(self.settings)
        self.binding = GenerationJobBinding(JOB, OWNER, PROJECT, 2, LEASE)

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_binding_lookup_uses_exact_job_attempt_lease_and_server_credentials(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.request.return_value = _response([_lease_row()])
        factory.return_value = client

        binding = self.repo.get_current_binding(JOB, 2, LEASE)

        self.assertEqual(binding, self.binding)
        factory.assert_called_once()
        self.assertFalse(factory.call_args.kwargs["follow_redirects"])
        call = client.request.call_args
        self.assertEqual(call.args[0], "GET")
        self.assertEqual(call.args[1], "https://pwa-test.supabase.co/rest/v1/generation_jobs")
        self.assertEqual(call.kwargs["params"]["id"], f"eq.{JOB}")
        self.assertEqual(call.kwargs["params"]["attempt_count"], "eq.2")
        self.assertEqual(call.kwargs["params"]["lease_token"], f"eq.{LEASE}")
        self.assertEqual(call.kwargs["headers"]["apikey"], "server-only-test-secret")
        self.assertNotIn("server-only-test-secret", repr(binding))

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_missing_or_expired_lease_is_rejected(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        factory.return_value = client

        client.request.return_value = _response([])
        with self.assertRaises(WorkerLeaseLost):
            self.repo.get_current_binding(JOB, 2, LEASE)

        client.request.return_value = _response([_lease_row(datetime.now(timezone.utc) - timedelta(seconds=1))])
        with self.assertRaises(WorkerLeaseLost):
            self.repo.get_current_binding(JOB, 2, LEASE)

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_malformed_or_ambiguous_binding_fails_closed(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        factory.return_value = client
        client.request.return_value = _response([_lease_row(), _lease_row()])

        with self.assertRaises(GenerationMediaRepositoryError) as caught:
            self.repo.get_current_binding(JOB, 2, LEASE)
        self.assertEqual(str(caught.exception), "generation_media_binding_response_invalid")

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_atomic_commit_sends_only_trusted_fields_and_parses_safe_receipt(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.request.return_value = _response(_asset_row())
        factory.return_value = client

        asset, created = self.repo.commit_asset_if_lease_current(
            self.binding,
            object_path=PATH,
            file_name=f"generated-{str(JOB)[:8]}.png",
            file_type="image/png",
            size_bytes=128,
            sha256=SHA,
        )

        self.assertTrue(created)
        self.assertEqual(asset.asset_id, ASSET)
        self.assertEqual(asset.owner_id, OWNER)
        self.assertEqual(asset.project_id, PROJECT)
        self.assertEqual(asset.sha256, SHA)
        self.assertFalse(asset.reused_existing)
        call = client.request.call_args
        self.assertEqual(call.args[0], "POST")
        self.assertTrue(call.args[1].endswith("/rpc/commit_generation_media_asset"))
        self.assertEqual(call.kwargs["json"]["p_job_id"], str(JOB))
        self.assertEqual(call.kwargs["json"]["p_lease_token"], str(LEASE))
        self.assertEqual(call.kwargs["json"]["p_object_path"], PATH)
        self.assertEqual(call.kwargs["json"]["p_sha256"], SHA)
        self.assertNotIn("owner_id", call.kwargs["json"])
        self.assertNotIn("project_id", call.kwargs["json"])

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_idempotent_commit_returns_existing_asset_as_reused(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.request.return_value = _response(_asset_row(created=False))
        factory.return_value = client

        asset, created = self.repo.commit_asset_if_lease_current(
            self.binding, object_path=PATH,
            file_name=f"generated-{str(JOB)[:8]}.png",
            file_type="image/png", size_bytes=128, sha256=SHA,
        )
        self.assertFalse(created)
        self.assertTrue(asset.reused_existing)

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_new_commit_receipt_must_match_uploaded_checksum_size_and_attempt(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        malformed = _asset_row()[0]
        malformed["metadata"]["sha256"] = "b" * 64
        client.request.return_value = _response([malformed])
        factory.return_value = client

        with self.assertRaises(CommitOutcomeUnknown):
            self.repo.commit_asset_if_lease_current(
                self.binding, object_path=PATH,
                file_name=f"generated-{str(JOB)[:8]}.png",
                file_type="image/png", size_bytes=128, sha256=SHA,
            )

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_stale_worker_rpc_code_maps_to_lease_lost(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        request = httpx.Request("POST", "https://pwa-test.supabase.co/rest/v1/rpc/commit_generation_media_asset")
        response = httpx.Response(409, request=request, json={"code": "55000", "message": "stale"})
        client.request.return_value = MagicMock(
            status_code=409,
            json=MagicMock(return_value={"code": "55000", "message": "stale"}),
            raise_for_status=MagicMock(side_effect=httpx.HTTPStatusError("stale", request=request, response=response)),
        )
        factory.return_value = client

        with self.assertRaises(WorkerLeaseLost):
            self.repo.commit_asset_if_lease_current(
                self.binding, object_path=PATH,
                file_name=f"generated-{str(JOB)[:8]}.png",
                file_type="image/png", size_bytes=128, sha256=SHA,
            )

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_transport_failure_after_commit_call_is_marked_outcome_unknown(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.request.side_effect = httpx.ReadTimeout("network timeout")
        factory.return_value = client

        with self.assertRaises(CommitOutcomeUnknown):
            self.repo.commit_asset_if_lease_current(
                self.binding, object_path=PATH,
                file_name=f"generated-{str(JOB)[:8]}.png",
                file_type="image/png", size_bytes=128, sha256=SHA,
            )

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_definitive_client_error_is_marked_commit_rejected(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        request = httpx.Request("POST", "https://pwa-test.supabase.co/rest/v1/rpc/commit_generation_media_asset")
        response = httpx.Response(400, request=request, json={"code": "22023"})
        client.request.return_value = MagicMock(
            status_code=400,
            json=MagicMock(return_value={"code": "22023"}),
            raise_for_status=MagicMock(side_effect=httpx.HTTPStatusError("rejected", request=request, response=response)),
        )
        factory.return_value = client

        with self.assertRaises(CommitRejected):
            self.repo.commit_asset_if_lease_current(
                self.binding, object_path=PATH,
                file_name=f"generated-{str(JOB)[:8]}.png",
                file_type="image/png", size_bytes=128, sha256=SHA,
            )

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_foreign_owner_or_project_in_rpc_receipt_is_rejected(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.request.return_value = _response(_asset_row(owner=UUID("77777777-7777-4777-8777-777777777777")))
        factory.return_value = client

        with self.assertRaises(CommitOutcomeUnknown):
            self.repo.commit_asset_if_lease_current(
                self.binding, object_path=PATH,
                file_name=f"generated-{str(JOB)[:8]}.png",
                file_type="image/png", size_bytes=128, sha256=SHA,
            )

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_lost_response_reconciliation_reads_job_then_owner_scoped_media_row(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        job = {
            "id": str(JOB), "user_id": str(OWNER), "project_id": str(PROJECT),
            "status": "succeeded", "attempt_count": 2, "result_asset_id": str(ASSET),
        }
        mapping = {
            "job_id": str(JOB), "asset_id": str(ASSET),
            "owner_id": str(OWNER), "project_id": str(PROJECT),
            "job_attempt": 2, "file_name": f"generated-{str(JOB)[:8]}.png",
            "file_type": "image/png", "size_bytes": 128,
            "sha256": SHA, "category": "image", "schema_version": 1,
        }
        media = _asset_row()[0]
        media["id"] = media.pop("asset_id")
        client.request.side_effect = [
            _response([job]), _response([mapping]), _response([media])
        ]
        factory.return_value = client

        asset = self.repo.get_committed_asset(JOB, 2, LEASE)

        self.assertIsNotNone(asset)
        self.assertEqual(asset.asset_id, ASSET)
        self.assertEqual(asset.owner_id, OWNER)
        self.assertEqual(asset.project_id, PROJECT)
        self.assertTrue(asset.reused_existing)
        self.assertEqual(client.request.call_count, 3)
        self.assertTrue(client.request.call_args_list[1].args[1].endswith("/rest/v1/generation_media_asset_commits"))
        self.assertEqual(client.request.call_args_list[1].kwargs["params"]["job_id"], f"eq.{JOB}")
        self.assertEqual(client.request.call_args_list[1].kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertEqual(client.request.call_args_list[2].kwargs["params"]["owner_id"], f"eq.{OWNER}")
        self.assertNotIn("storage_path", client.request.call_args_list[2].kwargs["params"]["select"])

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_lost_response_reconciliation_returns_none_for_nonmatching_attempt(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        job = {
            "id": str(JOB), "user_id": str(OWNER), "project_id": str(PROJECT),
            "status": "succeeded", "attempt_count": 3, "result_asset_id": str(ASSET),
        }
        client.request.return_value = _response([job])
        factory.return_value = client

        self.assertIsNone(self.repo.get_committed_asset(JOB, 2, LEASE))
        self.assertEqual(client.request.call_count, 1)

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_lost_response_reconciliation_rejects_cross_owner_asset(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        job = {
            "id": str(JOB), "user_id": str(OWNER), "project_id": str(PROJECT),
            "status": "succeeded", "attempt_count": 2, "result_asset_id": str(ASSET),
        }
        mapping = {
            "job_id": str(JOB), "asset_id": str(ASSET),
            "owner_id": str(OWNER), "project_id": str(PROJECT),
            "job_attempt": 2, "file_name": f"generated-{str(JOB)[:8]}.png",
            "file_type": "image/png", "size_bytes": 128,
            "sha256": SHA, "category": "image", "schema_version": 1,
        }
        foreign = _asset_row(owner=UUID("77777777-7777-4777-8777-777777777777"))[0]
        foreign["id"] = foreign.pop("asset_id")
        client.request.side_effect = [_response([job]), _response([mapping]), _response([foreign])]
        factory.return_value = client

        with self.assertRaises(GenerationMediaRepositoryError):
            self.repo.get_committed_asset(JOB, 2, LEASE)

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_lost_response_reconciliation_rejects_missing_private_mapping_even_if_metadata_looks_canonical(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        job = {
            "id": str(JOB), "user_id": str(OWNER), "project_id": str(PROJECT),
            "status": "succeeded", "attempt_count": 2, "result_asset_id": str(ASSET),
        }
        # A user-writable media row can carry convincing generation metadata,
        # but without the private server-only mapping it is not a valid receipt.
        client.request.side_effect = [_response([job]), _response([])]
        factory.return_value = client

        with self.assertRaises(GenerationMediaRepositoryError) as caught:
            self.repo.get_committed_asset(JOB, 2, LEASE)
        self.assertEqual(str(caught.exception), "generation_media_canonical_mapping_missing")
        self.assertEqual(client.request.call_count, 2)
        self.assertTrue(client.request.call_args_list[1].args[1].endswith("/rest/v1/generation_media_asset_commits"))

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_orphan_cleanup_is_enqueued_with_exact_owner_path_and_safe_reason(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        client.request.return_value = _response(str(uuid4()))
        factory.return_value = client

        self.repo.record_orphan_cleanup(
            owner_id=OWNER, object_path=PATH, reason="media_record_failed"
        )
        call = client.request.call_args
        self.assertTrue(call.args[1].endswith("/rpc/enqueue_generation_media_cleanup"))
        self.assertEqual(call.kwargs["json"], {
            "p_owner_id": str(OWNER),
            "p_object_path": PATH,
            "p_reason_code": "media_record_failed",
        })

    def test_invalid_owner_path_reason_and_integrity_values_are_rejected_before_network(self):
        with patch("app.services.generation_media_repository.httpx.Client") as factory:
            with self.assertRaises(ValueError):
                self.repo.commit_asset_if_lease_current(
                    self.binding, object_path=f"{PROJECT}/generated/{OBJECT}.png",
                    file_name=f"generated-{str(JOB)[:8]}.png",
                    file_type="image/png", size_bytes=128, sha256=SHA,
                )
            with self.assertRaises(ValueError):
                self.repo.record_orphan_cleanup(
                    owner_id=OWNER, object_path=PATH, reason="untrusted-reason"
                )
            with self.assertRaises(ValueError):
                self.repo.record_orphan_cleanup(
                    owner_id=OWNER, object_path=f"{PROJECT}/generated/{OBJECT}.png",
                    reason="media_record_failed"
                )
            factory.assert_not_called()

    @patch("app.services.generation_media_repository.httpx.Client")
    def test_upstream_error_body_and_secret_are_not_exposed(self, factory):
        client = MagicMock()
        client.__enter__.return_value = client
        client.__exit__.return_value = None
        request = httpx.Request("POST", "https://pwa-test.supabase.co/rest/v1/rpc/enqueue")
        response = httpx.Response(503, request=request, text="private-storage-path-and-secret")
        client.request.return_value = MagicMock(
            status_code=503,
            json=MagicMock(return_value={"message": "private-storage-path-and-secret"}),
            raise_for_status=MagicMock(side_effect=httpx.HTTPStatusError(
                "private-storage-path-and-secret", request=request, response=response
            )),
        )
        factory.return_value = client

        with self.assertRaises(GenerationMediaRepositoryError) as caught:
            self.repo.record_orphan_cleanup(owner_id=OWNER, object_path=PATH, reason="media_record_failed")
        self.assertEqual(str(caught.exception), "generation_media_cleanup_enqueue_failed")
        self.assertNotIn("private-storage-path", str(caught.exception))
        self.assertNotIn("server-only-test-secret", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
