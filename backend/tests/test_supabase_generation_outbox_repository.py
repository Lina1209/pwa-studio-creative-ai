import unittest

from app.core.config import Settings
from app.services.generation_outbox_worker import GenerationJobEnvelope
from app.services.provider_adapter import ProviderJobStatus, ProviderRequest
from app.services.provider_contract import Modality
from app.services.supabase_generation_outbox_repository import (
    GenerationOutboxPersistenceError,
    SupabaseGenerationOutboxRepository,
)


class SupabaseGenerationOutboxRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.job = GenerationJobEnvelope(
            job_id="job-1", provider="fake", model="image-v1",
            request=ProviderRequest(
                request_id="request-1", modality=Modality.IMAGE,
                model="image-v1", prompt="private prompt", parameters={"ratio": "1:1"},
            ),
        )

    def make_repository(self, response=None):
        def rpc(name, payload):
            self.calls.append((name, payload))
            if callable(response):
                return response(name, payload)
            if isinstance(response, dict):
                return response.get(name)
            return response

        return SupabaseGenerationOutboxRepository(
            Settings(supabase_url="https://example.supabase.co",
                     supabase_service_role_key="server-only-test-key"),
            job_loader=lambda job_id: self.job,
            rpc_call=rpc,
        )

    def test_claim_maps_database_lease_to_typed_worker_event(self):
        row = {
            "outbox_id": "outbox-1", "job_id": "job-1",
            "event_type": "generation.submit", "event_key": "event-idempotency-key",
            "lease_owner": "worker-a", "fencing_token": 4, "attempt": 2,
        }
        repo = self.make_repository({"claim_generation_outbox": [row]})
        events = repo.claim(
            worker_id="worker-a", limit=3, lease_seconds=60,
            allow_expired_reclaim=False, event_type="generation.submit",
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].lease.fencing_token, 4)
        self.assertEqual(events[0].lease.attempt, 2)
        self.assertEqual(self.calls[0][1]["p_event_type"], "generation.submit")

    def test_claim_rejects_boolean_or_malformed_counters(self):
        row = {
            "outbox_id": "outbox-1", "job_id": "job-1",
            "event_type": "generation.submit", "event_key": "event-idempotency-key",
            "lease_owner": "worker-a", "fencing_token": True, "attempt": 1,
        }
        repo = self.make_repository({"claim_generation_outbox": [row]})
        with self.assertRaises(GenerationOutboxPersistenceError):
            repo.claim(worker_id="worker-a", limit=1, lease_seconds=60,
                       allow_expired_reclaim=False, event_type="generation.submit")

    def test_repository_uses_only_service_rpc_operations(self):
        outcomes = {
            "mark_generation_job_submitting": "submitting",
            "record_generation_job_submission": "recorded",
            "ack_generation_outbox": "delivered",
            "retry_generation_outbox": "retry_scheduled",
            "mark_generation_outbox_unknown": "reconciliation_queued",
            "fail_generation_before_submit": "failed_no_charge",
        }
        repo = self.make_repository(outcomes)
        event = repo.claim(
            worker_id="worker-a", limit=1, lease_seconds=60,
            allow_expired_reclaim=False, event_type="generation.submit",
        )
        # The outcome map above intentionally contains no claim row.
        self.assertEqual(event, [])
        from app.services.generation_outbox_worker import ClaimedGenerationEvent
        from app.services.outbox_worker_contract import OutboxLease
        claimed = ClaimedGenerationEvent(
            "outbox-1", "job-1", "generation.submit",
            OutboxLease("event-idempotency-key", "worker-a", 1, 1),
        )
        self.assertEqual(repo.load_job("job-1"), self.job)
        repo.mark_submitting(claimed)
        repo.record_submission(claimed, "provider-job-1", ProviderJobStatus.ACCEPTED)
        repo.acknowledge(claimed)
        repo.retry(claimed, failure_class="pre_submit_transient",
                   delay_seconds=10, max_attempts=3)
        repo.mark_unknown(claimed, reason_code="ambiguous")
        repo.fail_before_submit(claimed, reason_code="preflight")
        names = [name for name, _ in self.calls]
        self.assertEqual(names[1:], [
            "mark_generation_job_submitting",
            "record_generation_job_submission",
            "ack_generation_outbox",
            "retry_generation_outbox",
            "mark_generation_outbox_unknown",
            "fail_generation_before_submit",
        ])
        self.assertEqual(
            self.calls[2][1]["p_provider_status"], "accepted",
        )

    def test_rpc_transport_errors_are_normalized(self):
        def fail(_name, _payload):
            raise OSError("secret or transport details must not leak")
        repo = self.make_repository(fail)
        with self.assertRaises(GenerationOutboxPersistenceError):
            repo.claim(worker_id="worker-a", limit=1, lease_seconds=60,
                       allow_expired_reclaim=False, event_type="generation.submit")


if __name__ == "__main__":
    unittest.main()
