import unittest

from app.services.generation_outbox_worker import ClaimedGenerationEvent
from app.services.generation_reconciliation_worker import (
    GenerationReconciliationWorker, ReconciliationJob,
)
from app.services.outbox_worker_contract import OutboxLease
from app.services.provider_adapter import ProviderJobStatus, ProviderStatus


class Adapter:
    def __init__(self, status):
        self.status = status
        self.status_calls = []
        self.submit_calls = 0

    def get_status(self, provider_job_id):
        self.status_calls.append(provider_job_id)
        return self.status

    def submit(self, *args, **kwargs):
        self.submit_calls += 1
        raise AssertionError("reconciliation must never submit")

    def cancel(self, *args, **kwargs):
        raise AssertionError("reconciliation must never cancel")

    def collect(self, *args, **kwargs):
        raise AssertionError("reconciliation must never collect")


class Repository:
    def __init__(self, event, job):
        self.event, self.job = event, job
        self.calls = []
        self.claim_args = None

    def claim(self, **kwargs):
        self.claim_args = kwargs
        return [self.event]

    def load_reconciliation_job(self, job_id):
        self.calls.append(("load", job_id))
        return self.job

    def record_provider_observation(self, event, status):
        self.calls.append(("observe", status.status))

    def acknowledge(self, event):
        self.calls.append(("ack", event.outbox_id))

    def retry_reconciliation(self, event, **kwargs):
        self.calls.append(("retry", kwargs))


class Resolver:
    def __init__(self, adapter):
        self.adapter = adapter

    def resolve(self, provider, model):
        return self.adapter


def fixture(status):
    event = ClaimedGenerationEvent(
        "outbox-1", "job-1", "generation.reconcile",
        OutboxLease("lease-key", "worker", 1, 1),
    )
    job = ReconciliationJob("job-1", "fake", "model-v1", "provider-job-42")
    repo, adapter = Repository(event, job), Adapter(status)
    worker = GenerationReconciliationWorker(
        repo, Resolver(adapter), worker_id="reconcile-worker",
    )
    return worker, repo, adapter


class ReconciliationWorkerTests(unittest.TestCase):
    def test_terminal_success_is_recorded_then_acked_without_wallet_action(self):
        worker, repo, adapter = fixture(ProviderStatus(ProviderJobStatus.SUCCEEDED))
        result = worker.run_once()
        self.assertEqual(result.terminal_observations, 1)
        self.assertEqual(adapter.status_calls, ["provider-job-42"])
        self.assertEqual(adapter.submit_calls, 0)
        self.assertEqual([c[0] for c in repo.calls], ["load", "observe", "ack"])

    def test_running_status_is_requeued(self):
        worker, repo, _ = fixture(ProviderStatus(ProviderJobStatus.RUNNING))
        result = worker.run_once()
        self.assertEqual(result.still_running, 1)
        self.assertEqual(repo.calls[-1][0], "retry")

    def test_unknown_status_is_requeued_and_not_refunded(self):
        worker, repo, _ = fixture(ProviderStatus(ProviderJobStatus.UNKNOWN))
        result = worker.run_once()
        self.assertEqual(result.unknown, 1)
        self.assertEqual(repo.calls[-1][0], "retry")
        self.assertFalse(any(c[0] in {"capture", "release", "submit"} for c in repo.calls))

    def test_claim_is_filtered_to_reconciliation_events(self):
        worker, repo, _ = fixture(ProviderStatus(ProviderJobStatus.SUCCEEDED))
        worker.run_once()
        self.assertEqual(repo.claim_args["event_type"], "generation.reconcile")

    def test_invalid_bounds_rejected(self):
        event = ClaimedGenerationEvent(
            "o", "j", "generation.reconcile", OutboxLease("k", "w", 1, 1),
        )
        repo = Repository(event, ReconciliationJob("j", "p", "m", "provider-id"))
        with self.assertRaises(ValueError):
            GenerationReconciliationWorker(repo, Resolver(Adapter(
                ProviderStatus(ProviderJobStatus.UNKNOWN)
            )), worker_id="w", batch_size=0)


if __name__ == "__main__":
    unittest.main()
