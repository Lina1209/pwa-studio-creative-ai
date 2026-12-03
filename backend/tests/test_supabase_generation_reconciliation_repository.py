import unittest

from app.core.config import Settings
from app.services.generation_reconciliation_worker import ReconciliationJob
from app.services.provider_adapter import ProviderJobStatus, ProviderStatus
from app.services.supabase_generation_reconciliation_repository import (
    GenerationReconciliationPersistenceError,
    SupabaseGenerationReconciliationRepository,
)


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.job = ReconciliationJob("job-1", "provider-x", "model-v1", "remote-1")

    def make_repo(self, responses):
        def rpc(name, payload):
            self.calls.append((name, payload))
            value = responses.get(name)
            return value(payload) if callable(value) else value
        return SupabaseGenerationReconciliationRepository(
            Settings(supabase_url="https://example.supabase.co",
                     supabase_service_role_key="test-only"),
            job_loader=lambda job_id: self.job,
            rpc_call=rpc,
        )

    def test_claim_is_hard_filtered_and_maps_fencing(self):
        repo = self.make_repo({"claim_generation_outbox": [{
            "outbox_id": "out-1", "job_id": "job-1",
            "event_type": "generation.reconcile", "event_key": "event-key-123456",
            "lease_owner": "worker-1", "fencing_token": 7, "attempt": 2,
        }]})
        events = repo.claim(worker_id="worker-1", limit=3, lease_seconds=60,
                            allow_expired_reclaim=False, event_type="generation.reconcile")
        self.assertEqual(events[0].lease.fencing_token, 7)
        self.assertEqual(self.calls[0][1]["p_event_type"], "generation.reconcile")
        with self.assertRaises(GenerationReconciliationPersistenceError):
            repo.claim(worker_id="worker-1", limit=1, lease_seconds=60,
                       allow_expired_reclaim=False, event_type="generation.submit")

    def test_observation_retry_and_ack_use_fenced_rpc(self):
        repo = self.make_repo({
            "record_generation_reconciliation_observation": "recorded",
            "retry_generation_reconciliation": "retry_scheduled",
            "ack_generation_outbox": "delivered",
        })
        from app.services.generation_outbox_worker import ClaimedGenerationEvent
        from app.services.outbox_worker_contract import OutboxLease
        event = ClaimedGenerationEvent(
            "out-1", "job-1", "generation.reconcile",
            OutboxLease("event-key-123456", "worker-1", 7, 2),
        )
        repo.record_provider_observation(event, ProviderStatus(ProviderJobStatus.RUNNING))
        repo.retry_reconciliation(event, delay_seconds=60,
                                  reason_code="provider_job_still_running")
        repo.acknowledge(event)
        self.assertEqual([c[0] for c in self.calls], [
            "record_generation_reconciliation_observation",
            "retry_generation_reconciliation", "ack_generation_outbox",
        ])
        self.assertEqual(self.calls[0][1]["p_provider_job_id"], "remote-1")
        self.assertEqual(self.calls[0][1]["p_provider_status"], "running")
        self.assertEqual(self.calls[1][1]["p_fencing_token"], 7)

    def test_missing_job_or_rpc_failure_fails_closed(self):
        repo = self.make_repo({"record_generation_reconciliation_observation": "conflict"})
        from app.services.generation_outbox_worker import ClaimedGenerationEvent
        from app.services.outbox_worker_contract import OutboxLease
        event = ClaimedGenerationEvent(
            "out-1", "job-1", "generation.reconcile",
            OutboxLease("event-key-123456", "worker-1", 7, 2),
        )
        with self.assertRaises(GenerationReconciliationPersistenceError):
            repo.record_provider_observation(event, ProviderStatus(ProviderJobStatus.UNKNOWN))

        def fail(_name, _payload):
            raise OSError("private transport details")
        bad = SupabaseGenerationReconciliationRepository(
            Settings(supabase_url="https://example.supabase.co",
                     supabase_service_role_key="test-only"),
            job_loader=lambda _: self.job, rpc_call=fail,
        )
        with self.assertRaises(GenerationReconciliationPersistenceError):
            bad.claim(worker_id="worker-1", limit=1, lease_seconds=60,
                      allow_expired_reclaim=False, event_type="generation.reconcile")


if __name__ == "__main__":
    unittest.main()
