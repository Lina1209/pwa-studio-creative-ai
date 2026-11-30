import unittest
from uuid import UUID, uuid4

import httpx

from app.services.generation_media_cleanup_worker import (
    ClaimedGenerationCleanup,
    run_generation_cleanup_batch,
    retry_delay_seconds,
)

OWNER = UUID("11111111-1111-4111-8111-111111111111")
OBJECT = UUID("22222222-2222-4222-8222-222222222222")
PATH = f"{OWNER}/generated/{OBJECT}.png"


class FakeRepository:
    def __init__(self, claims, complete_result=True, fail_result="retry", referenced=False):
        self.claims = list(claims)
        self.referenced = referenced
        self.complete_result = complete_result
        self.fail_result = fail_result
        self.claim_args = None
        self.completed = []
        self.failed = []

    def claim_batch(self, **kwargs):
        self.claim_args = kwargs
        return self.claims[:kwargs["batch_size"]]

    def is_referenced(self, claim):
        return self.referenced

    def complete(self, claim):
        self.completed.append(claim)
        return self.complete_result

    def fail(self, claim, **kwargs):
        self.failed.append((claim, kwargs))
        return self.fail_result


class FakeStorage:
    def __init__(self, status=204, error=None):
        self.status = status
        self.error = error
        self.calls = []

    def delete_status(self, *, bucket, object_path):
        self.calls.append((bucket, object_path))
        if self.error:
            raise self.error
        return self.status


def make_claim(path=PATH, owner=OWNER, attempt=1):
    return ClaimedGenerationCleanup(
        cleanup_job_id=uuid4(),
        owner_id=owner,
        object_path=path,
        reason_code="media_record_failed",
        attempt_count=attempt,
        lease_token=uuid4(),
    )


class GenerationMediaCleanupWorkerTests(unittest.TestCase):
    def test_success_and_missing_object_are_idempotent_completion(self):
        for status in (200, 204, 404):
            with self.subTest(status=status):
                claim = make_claim()
                repo, storage = FakeRepository([claim]), FakeStorage(status)
                result = run_generation_cleanup_batch(repo, storage, worker_id="cleanup-1")
                self.assertEqual(result.completed, 1)
                self.assertEqual(storage.calls, [("studio-media", PATH)])
                self.assertEqual(repo.completed, [claim])
                self.assertEqual(repo.failed, [])

    def test_referenced_media_object_is_completed_without_storage_delete(self):
        claim = make_claim()
        repo, storage = FakeRepository([claim], referenced=True), FakeStorage(204)
        result = run_generation_cleanup_batch(repo, storage, worker_id="cleanup-referenced")
        self.assertEqual(result.completed, 1)
        self.assertEqual(repo.completed, [claim])
        self.assertEqual(storage.calls, [])
        self.assertEqual(repo.failed, [])

    def test_transient_http_status_schedules_bounded_retry(self):
        for status in (408, 425, 429, 500, 503, 599):
            with self.subTest(status=status):
                claim = make_claim(attempt=3)
                repo, storage = FakeRepository([claim]), FakeStorage(status)
                result = run_generation_cleanup_batch(
                    repo, storage, worker_id="cleanup-2",
                    retry_delay_factory=lambda attempt: 77,
                )
                self.assertEqual(result.retry_scheduled, 1)
                self.assertEqual(repo.failed[0][1], {
                    "error_code": "storage_transient_failure",
                    "retryable": True,
                    "retry_after_seconds": 77,
                })

    def test_auth_failure_and_permanent_4xx_are_dead_letter_candidates(self):
        for status, code in (
            (401, "storage_operator_action_required"),
            (403, "storage_operator_action_required"),
            (400, "storage_permanent_rejection"),
            (422, "storage_permanent_rejection"),
        ):
            with self.subTest(status=status):
                claim = make_claim()
                repo, storage = FakeRepository([claim], fail_result="dead_letter"), FakeStorage(status)
                result = run_generation_cleanup_batch(repo, storage, worker_id="cleanup-3")
                self.assertEqual(result.dead_lettered, 1)
                self.assertEqual(repo.failed[0][1]["error_code"], code)
                self.assertFalse(repo.failed[0][1]["retryable"])

    def test_cross_owner_path_is_rejected_before_storage(self):
        claim = make_claim(path=f"{uuid4()}/generated/{OBJECT}.png")
        repo, storage = FakeRepository([claim], fail_result="dead_letter"), FakeStorage(204)
        result = run_generation_cleanup_batch(repo, storage, worker_id="cleanup-4")
        self.assertEqual(result.dead_lettered, 1)
        self.assertEqual(storage.calls, [])
        self.assertEqual(repo.failed[0][1]["error_code"], "cleanup_owner_path_mismatch")

    def test_invalid_path_is_rejected_before_storage(self):
        claim = make_claim(path="../escape.png")
        repo, storage = FakeRepository([claim], fail_result="dead_letter"), FakeStorage(204)
        result = run_generation_cleanup_batch(repo, storage, worker_id="cleanup-5")
        self.assertEqual(result.dead_lettered, 1)
        self.assertEqual(storage.calls, [])
        self.assertEqual(repo.failed[0][1]["error_code"], "private_media_path_rejected")

    def test_transport_failures_are_retryable_without_leaking_exception_text(self):
        for error in (TimeoutError("secret url"), ConnectionError("private path"), httpx.ReadTimeout("token")):
            with self.subTest(error=type(error).__name__):
                claim = make_claim()
                repo, storage = FakeRepository([claim]), FakeStorage(error=error)
                result = run_generation_cleanup_batch(
                    repo, storage, worker_id="cleanup-6",
                    retry_delay_factory=lambda attempt: 30,
                )
                self.assertEqual(result.retry_scheduled, 1)
                self.assertEqual(repo.failed[0][1]["error_code"], "storage_transport_failure")
                self.assertNotIn(str(error), str(repo.failed[0][1]))

    def test_stale_completion_and_failure_are_counted_as_lost_lease(self):
        claim = make_claim()
        repo, storage = FakeRepository([claim], complete_result=False), FakeStorage(204)
        result = run_generation_cleanup_batch(repo, storage, worker_id="cleanup-7")
        self.assertEqual(result.stale_or_lost_lease, 1)
        self.assertEqual(result.completed, 0)

        claim = make_claim()
        repo, storage = FakeRepository([claim], fail_result="stale_lease"), FakeStorage(503)
        result = run_generation_cleanup_batch(repo, storage, worker_id="cleanup-8")
        self.assertEqual(result.stale_or_lost_lease, 1)
        self.assertEqual(result.retry_scheduled, 0)

    def test_worker_claim_bounds_match_database_protocol(self):
        repo, storage = FakeRepository([]), FakeStorage()
        for kwargs in (
            {"worker_id": "", "batch_size": 1, "lease_seconds": 120},
            {"worker_id": "worker", "batch_size": 21, "lease_seconds": 120},
            {"worker_id": "worker", "batch_size": 1, "lease_seconds": 29},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                run_generation_cleanup_batch(repo, storage, **kwargs)

    def test_retry_delay_is_bounded_and_rejects_invalid_attempt(self):
        self.assertEqual(retry_delay_seconds(1, randbelow=lambda n: n - 1), 30)
        self.assertEqual(retry_delay_seconds(99, randbelow=lambda n: n - 1), 21600)
        with self.assertRaises(ValueError):
            retry_delay_seconds(0)


if __name__ == "__main__":
    unittest.main()
