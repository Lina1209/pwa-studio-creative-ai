import unittest

from app.services.generation_outbox_worker import (
    ClaimedGenerationEvent,
    GenerationJobEnvelope,
    GenerationOutboxWorker,
    RegistryProviderAdapterResolver,
)
from app.services.outbox_worker_contract import OutboxLease
from app.services.provider_adapter import (
    ProviderAdapterError,
    ProviderJobStatus,
    ProviderNotSubmittedRetryable,
    ProviderOutcomeUnknown,
    ProviderRequest,
    ProviderSubmission,
)
from app.services.provider_contract import (
    Modality, ProviderModel, ProviderRegistry,
)


class FakeAdapter:
    def __init__(self, outcome=None):
        self.outcome = outcome
        self.calls = []

    def submit(self, request, *, idempotency_key):
        self.calls.append((request, idempotency_key))
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome or ProviderSubmission("provider-job-1", ProviderJobStatus.ACCEPTED)

    def get_status(self, provider_job_id):
        raise AssertionError("status lookup is not part of submit worker")

    def cancel(self, provider_job_id):
        raise AssertionError("cancel is not part of submit worker")

    def collect(self, provider_job_id):
        raise AssertionError("collect is not part of submit worker")


class FakeRepository:
    def __init__(self, event=None, job=None):
        self.event = event
        self.job = job
        self.calls = []
        self.claim_kwargs = None
        self.fail_record_submission = False

    def claim(self, **kwargs):
        self.claim_kwargs = kwargs
        return [self.event] if self.event else []

    def load_job(self, job_id):
        self.calls.append(("load_job", job_id))
        return self.job

    def mark_submitting(self, event):
        self.calls.append(("mark_submitting", event.outbox_id))

    def record_submission(self, event, provider_job_id, status):
        self.calls.append(("record_submission", provider_job_id, status))
        if self.fail_record_submission:
            raise RuntimeError("synthetic persistence failure")

    def acknowledge(self, event):
        self.calls.append(("acknowledge", event.outbox_id))

    def retry(self, event, **kwargs):
        self.calls.append(("retry", kwargs))

    def mark_unknown(self, event, **kwargs):
        self.calls.append(("mark_unknown", kwargs))

    def fail_before_submit(self, event, **kwargs):
        self.calls.append(("fail_before_submit", kwargs))


def fixture(adapter_outcome=None, *, enabled=True, supports_idempotency=True):
    request = ProviderRequest(
        request_id="request-1", modality=Modality.IMAGE,
        model="fake-image-v1", prompt="test prompt",
        parameters={"aspect_ratio": "1:1"},
    )
    job = GenerationJobEnvelope(
        job_id="job-1", provider="fake", model="fake-image-v1", request=request,
    )
    event = ClaimedGenerationEvent(
        outbox_id="outbox-1", job_id="job-1", event_type="generation.submit",
        lease=OutboxLease("opaque-provider-idempotency-key", "worker-test", 1, 1),
    )
    repository = FakeRepository(event, job)
    adapter = FakeAdapter(adapter_outcome)
    registry = ProviderRegistry((ProviderModel(
        provider="fake", model="fake-image-v1", modality=Modality.IMAGE,
        version="v1", enabled=enabled, asynchronous=True,
        supports_status_lookup=True, supports_idempotency=supports_idempotency,
    ),))
    resolver = RegistryProviderAdapterResolver(registry, {("fake", "fake-image-v1"): adapter})
    worker = GenerationOutboxWorker(repository, resolver, worker_id="worker-test")
    return worker, repository, adapter


class GenerationOutboxWorkerTests(unittest.TestCase):
    def test_success_persists_provider_job_before_acknowledging(self):
        worker, repository, adapter = fixture()
        result = worker.run_once()
        self.assertEqual((result.claimed, result.delivered), (1, 1))
        self.assertEqual(adapter.calls[0][1], "opaque-provider-idempotency-key")
        names = [call[0] for call in repository.calls]
        self.assertLess(names.index("mark_submitting"), names.index("record_submission"))
        self.assertLess(names.index("record_submission"), names.index("acknowledge"))
        self.assertEqual(repository.claim_kwargs["event_type"], "generation.submit")
        self.assertFalse(repository.claim_kwargs["allow_expired_reclaim"])

    def test_ambiguous_outcome_is_parked_for_reconciliation_not_retried(self):
        worker, repository, adapter = fixture(ProviderOutcomeUnknown("timeout"))
        result = worker.run_once()
        self.assertEqual(result.unknown, 1)
        self.assertTrue(any(call[0] == "mark_unknown" for call in repository.calls))
        self.assertFalse(any(call[0] in {"retry", "acknowledge"} for call in repository.calls))

    def test_provider_reported_unknown_status_is_reconciled(self):
        worker, repository, _ = fixture(
            ProviderSubmission("provider-job-1", ProviderJobStatus.UNKNOWN),
        )
        result = worker.run_once()
        self.assertEqual(result.unknown, 1)
        self.assertTrue(any(call[0] == "mark_unknown" for call in repository.calls))
        self.assertFalse(any(call[0] == "acknowledge" for call in repository.calls))

    def test_persistence_failure_after_provider_acceptance_is_reconciled(self):
        worker, repository, _ = fixture()
        repository.fail_record_submission = True
        result = worker.run_once()
        self.assertEqual(result.unknown, 1)
        self.assertTrue(any(call[0] == "mark_unknown" for call in repository.calls))
        self.assertFalse(any(call[0] == "acknowledge" for call in repository.calls))

    def test_generic_adapter_error_is_ambiguous_by_default(self):
        worker, repository, _ = fixture(ProviderAdapterError("unspecified"))
        result = worker.run_once()
        self.assertEqual(result.unknown, 1)
        self.assertTrue(any(call[0] == "mark_unknown" for call in repository.calls))

    def test_only_explicit_pre_submit_failure_can_retry(self):
        worker, repository, _ = fixture(ProviderNotSubmittedRetryable("connection refused"))
        result = worker.run_once()
        self.assertEqual(result.retried, 1)
        retry = next(call for call in repository.calls if call[0] == "retry")
        self.assertEqual(retry[1]["failure_class"], "pre_submit_transient")
        self.assertFalse(any(call[0] in {"mark_unknown", "acknowledge"} for call in repository.calls))

    def test_disabled_or_non_idempotent_provider_fails_before_submission(self):
        for enabled, supports_idempotency in ((False, True), (True, False)):
            worker, repository, adapter = fixture(
                enabled=enabled, supports_idempotency=supports_idempotency,
            )
            result = worker.run_once()
            self.assertEqual(result.failed_before_submit, 1)
            self.assertEqual(adapter.calls, [])
            self.assertTrue(any(call[0] == "fail_before_submit" for call in repository.calls))
            self.assertFalse(any(call[0] == "mark_submitting" for call in repository.calls))

    def test_empty_batch_is_a_noop(self):
        worker, repository, adapter = fixture()
        repository.event = None
        result = worker.run_once()
        self.assertEqual(result.claimed, 0)
        self.assertEqual(adapter.calls, [])
        self.assertEqual(repository.calls, [])

    def test_worker_rejects_invalid_bounds(self):
        _, repository, resolver = fixture()
        with self.assertRaises(ValueError):
            GenerationOutboxWorker(repository, resolver, worker_id="worker", batch_size=0)


if __name__ == "__main__":
    unittest.main()
