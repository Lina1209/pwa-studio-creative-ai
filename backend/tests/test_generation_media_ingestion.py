import io
import unittest
from uuid import UUID

from app.core.config import Settings
from app.services.generation_media_ingestion import (
    CommitOutcomeUnknown,
    CommitRejected,
    GeneratedOutput,
    GenerationJobBinding,
    IngestedAsset,
    IngestionRejected,
    WorkerLeaseLost,
    ingest_generated_output,
)

OWNER = UUID("11111111-1111-4111-8111-111111111111")
JOB = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
LEASE = UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
ASSET = UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")


class FakeRepository:
    def __init__(self, *, stale=False, existing=False, commit_error=False, cleanup_error=False):
        self.binding = GenerationJobBinding(JOB, OWNER, None, 1, LEASE)
        self.stale = stale
        self.existing = existing
        self.commit_error = commit_error
        self.commit_unknown = False
        self.cleanup_error = cleanup_error
        self.reconcile_error = False
        self.cleanup_requests = []
        self.commit_calls = []
        self.asset = IngestedAsset(
            ASSET, OWNER, None, "generated-aaaaaaaa.png", "image/png",
            20, "a" * 64, "2026-11-30T00:00:00+00:00",
        )

    def get_current_binding(self, job_id, attempt, lease_token):
        if self.stale or job_id != JOB or attempt != 1 or lease_token != LEASE:
            raise WorkerLeaseLost("stale")
        return self.binding

    def get_committed_asset(self, job_id, attempt, lease_token):
        if self.reconcile_error:
            raise RuntimeError("database unavailable")
        return getattr(self, "committed_asset", None)

    def commit_asset_if_lease_current(self, binding, **kwargs):
        self.commit_calls.append((binding, kwargs))
        if self.commit_error:
            raise CommitRejected("database rejected commit")
        if self.commit_unknown:
            raise CommitOutcomeUnknown("database response lost")
        return self.asset, not self.existing

    def record_orphan_cleanup(self, **kwargs):
        if self.cleanup_error:
            raise RuntimeError("cleanup queue unavailable")
        self.cleanup_requests.append(kwargs)


class FakeStorage:
    def __init__(self, *, upload_error=False, delete_error=False):
        self.upload_error = upload_error
        self.delete_error = delete_error
        self.uploads = []
        self.deletes = []

    def upload(self, **kwargs):
        if self.upload_error:
            raise RuntimeError("storage upload failed")
        payload = b"".join(kwargs["chunks"])
        self.uploads.append({**kwargs, "payload": payload})

    def delete(self, **kwargs):
        if self.delete_error:
            raise RuntimeError("storage delete failed")
        self.deletes.append(kwargs)


class GenerationMediaIngestionTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )
        self.png = b"\x89PNG\r\n\x1a\n" + b"safe-test-image"
        self.output = GeneratedOutput(JOB, 1, LEASE, io.BytesIO(self.png), "image/png")

    def test_happy_path_uploads_private_owner_scoped_object_and_returns_safe_receipt(self):
        repo, storage = FakeRepository(), FakeStorage()
        asset = ingest_generated_output(self.settings, repo, storage, self.output)

        self.assertEqual(len(storage.uploads), 1)
        uploaded = storage.uploads[0]
        self.assertEqual(uploaded["bucket"], "studio-media")
        self.assertTrue(uploaded["object_path"].startswith(f"{OWNER}/generated/"))
        self.assertEqual(uploaded["content_type"], "image/png")
        self.assertEqual(uploaded["payload"], self.png)
        self.assertEqual(len(repo.commit_calls), 1)
        commit = repo.commit_calls[0][1]
        self.assertEqual(commit["file_type"], "image/png")
        self.assertEqual(commit["size_bytes"], len(self.png))
        self.assertEqual(commit["sha256"], __import__("hashlib").sha256(self.png).hexdigest())
        receipt = asset.browser_receipt()
        self.assertEqual(receipt["id"], str(ASSET))
        self.assertNotIn("storage_path", receipt)
        self.assertNotIn("bucket", receipt)
        self.assertEqual(receipt["metadata"]["moderation_status"], "pending")

    def test_provider_filename_is_not_accepted_or_used(self):
        # The worker handoff has no filename field; display names are server generated.
        repo, storage = FakeRepository(), FakeStorage()
        asset = ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(asset.file_name, "generated-aaaaaaaa.png")

    def test_unsupported_or_spoofed_output_rejected_before_storage(self):
        repo, storage = FakeRepository(), FakeStorage()
        bad = GeneratedOutput(JOB, 1, LEASE, io.BytesIO(b"not a png"), "image/png")
        with self.assertRaises(IngestionRejected):
            ingest_generated_output(self.settings, repo, storage, bad)
        self.assertEqual(storage.uploads, [])
        self.assertEqual(repo.commit_calls, [])

    def test_stale_worker_is_rejected_before_storage(self):
        repo, storage = FakeRepository(stale=True), FakeStorage()
        with self.assertRaises(WorkerLeaseLost):
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(storage.uploads, [])

    def test_stale_lease_at_atomic_commit_compensates_uploaded_object(self):
        repo, storage = FakeRepository(), FakeStorage()
        def lose_lease(binding, **kwargs):
            storage_path = storage.uploads[0]["object_path"]
            raise WorkerLeaseLost("lease reclaimed")
        repo.commit_asset_if_lease_current = lose_lease
        with self.assertRaises(WorkerLeaseLost):
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(len(storage.deletes), 1)
        self.assertEqual(storage.deletes[0]["bucket"], "studio-media")

    def test_stale_lease_response_reconciles_committed_asset_before_compensation(self):
        repo, storage = FakeRepository(), FakeStorage()
        repo.committed_asset = repo.asset
        def stale_after_upload(binding, **kwargs):
            raise WorkerLeaseLost("lease cleared after successful commit")
        repo.commit_asset_if_lease_current = stale_after_upload
        asset = ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(asset.asset_id, ASSET)
        self.assertEqual(len(storage.uploads), 1)
        self.assertEqual(storage.deletes, [])
        self.assertEqual(repo.cleanup_requests, [])

    def test_stale_lease_reconciliation_failure_retains_uploaded_object(self):
        repo, storage = FakeRepository(), FakeStorage()
        repo.reconcile_error = True
        def stale_after_upload(binding, **kwargs):
            raise WorkerLeaseLost("lease cleared after successful commit")
        repo.commit_asset_if_lease_current = stale_after_upload
        with self.assertRaises(IngestionRejected) as caught:
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(str(caught.exception), "generation_media_receipt_unavailable")
        self.assertEqual(len(storage.uploads), 1)
        self.assertEqual(storage.deletes, [])
        self.assertEqual(repo.cleanup_requests, [])

    def test_existing_job_asset_is_idempotently_reused_and_duplicate_object_removed(self):
        repo, storage = FakeRepository(existing=True), FakeStorage()
        asset = ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(asset.asset_id, ASSET)
        self.assertEqual(len(storage.deletes), 1)

    def test_metadata_failure_compensates_storage_object(self):
        repo, storage = FakeRepository(commit_error=True), FakeStorage()
        with self.assertRaises(IngestionRejected) as caught:
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(str(caught.exception), "media_record_failed")
        self.assertEqual(len(storage.deletes), 1)
        self.assertEqual(repo.cleanup_requests, [])

    def test_failed_compensation_enqueues_exact_orphan_cleanup(self):
        repo, storage = FakeRepository(commit_error=True), FakeStorage(delete_error=True)
        with self.assertRaises(IngestionRejected):
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(len(repo.cleanup_requests), 1)
        self.assertEqual(repo.cleanup_requests[0]["owner_id"], OWNER)
        self.assertTrue(repo.cleanup_requests[0]["object_path"].startswith(f"{OWNER}/generated/"))

    def test_repository_cannot_return_an_asset_owned_by_another_user(self):
        repo, storage = FakeRepository(), FakeStorage()
        foreign = IngestedAsset(
            ASSET, UUID("22222222-2222-4222-8222-222222222222"), None,
            "generated-aaaaaaaa.png", "image/png", len(self.png),
            "a" * 64, "2026-11-30T00:00:00+00:00",
        )
        repo.commit_asset_if_lease_current = lambda binding, **kwargs: (foreign, False)
        with self.assertRaises(IngestionRejected) as caught:
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(str(caught.exception), "asset_binding_mismatch")
        self.assertEqual(len(storage.deletes), 1)

    def test_lost_commit_response_reconciles_existing_asset_without_second_upload(self):
        repo, storage = FakeRepository(stale=True), FakeStorage()
        repo.committed_asset = repo.asset
        asset = ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(asset.asset_id, ASSET)
        self.assertEqual(storage.uploads, [])
        self.assertEqual(storage.deletes, [])

    def test_commit_response_loss_reconciles_before_any_compensating_delete(self):
        repo, storage = FakeRepository(), FakeStorage()
        repo.commit_unknown = True
        repo.committed_asset = repo.asset
        asset = ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(asset.asset_id, ASSET)
        self.assertEqual(len(storage.uploads), 1)
        self.assertEqual(storage.deletes, [])
        self.assertEqual(repo.cleanup_requests, [])

    def test_unknown_commit_outcome_with_no_receipt_still_retains_object(self):
        repo, storage = FakeRepository(), FakeStorage()
        repo.commit_unknown = True
        with self.assertRaises(IngestionRejected) as caught:
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(str(caught.exception), "media_commit_outcome_unknown")
        self.assertEqual(len(storage.uploads), 1)
        self.assertEqual(storage.deletes, [])
        self.assertEqual(repo.cleanup_requests, [])

    def test_unknown_commit_outcome_retains_object_instead_of_deleting_possible_asset(self):
        repo, storage = FakeRepository(), FakeStorage()
        repo.commit_unknown = True
        repo.reconcile_error = True
        with self.assertRaises(IngestionRejected) as caught:
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(str(caught.exception), "media_commit_outcome_unknown")
        self.assertEqual(len(storage.uploads), 1)
        self.assertEqual(storage.deletes, [])
        self.assertEqual(repo.cleanup_requests, [])

    def test_storage_upload_failure_never_inserts_metadata(self):
        repo, storage = FakeRepository(), FakeStorage(upload_error=True)
        with self.assertRaises(IngestionRejected) as caught:
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(str(caught.exception), "storage_upload_failed")
        self.assertEqual(repo.commit_calls, [])

    def test_repository_binding_must_match_exact_job_attempt_and_token(self):
        repo, storage = FakeRepository(), FakeStorage()
        repo.get_current_binding = lambda *args: GenerationJobBinding(JOB, OWNER, None, 2, LEASE)
        with self.assertRaises(WorkerLeaseLost):
            ingest_generated_output(self.settings, repo, storage, self.output)
        self.assertEqual(storage.uploads, [])


if __name__ == "__main__":
    unittest.main()
