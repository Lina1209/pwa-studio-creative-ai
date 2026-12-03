import unittest

from app.services.outbox_worker_contract import (
    OutboxContractError,
    OutboxIdentity,
    OutboxLease,
    OutboxState,
    validate_acknowledgement,
    validate_claim,
    validate_event_replay,
    validate_retry,
)


class OutboxWorkerContractTests(unittest.TestCase):
    def setUp(self):
        self.lease = OutboxLease("job-created:job-1", "worker-a", 7, 2)

    def test_pending_event_can_be_claimed(self):
        validate_claim(OutboxState.PENDING, lease_expired=False)

    def test_live_lease_cannot_be_stolen(self):
        with self.assertRaises(OutboxContractError):
            validate_claim(OutboxState.LEASED, lease_expired=False)

    def test_expired_lease_can_be_reclaimed(self):
        validate_claim(OutboxState.LEASED, lease_expired=True)

    def test_delivered_or_dead_event_cannot_be_claimed(self):
        for state in (OutboxState.DELIVERED, OutboxState.DEAD):
            with self.assertRaises(OutboxContractError):
                validate_claim(state, lease_expired=True)

    def test_acknowledgement_requires_exact_current_lease(self):
        validate_acknowledgement(OutboxState.LEASED, self.lease, self.lease)
        stale = OutboxLease("job-created:job-1", "worker-old", 6, 1)
        with self.assertRaises(OutboxContractError):
            validate_acknowledgement(OutboxState.LEASED, stale, self.lease)

    def test_acknowledgement_rejects_non_leased_state(self):
        with self.assertRaises(OutboxContractError):
            validate_acknowledgement(OutboxState.PENDING, self.lease, self.lease)

    def test_retry_returns_to_pending_until_attempt_cap(self):
        self.assertEqual(
            validate_retry(OutboxState.LEASED, self.lease, self.lease, max_attempts=3),
            OutboxState.PENDING,
        )

    def test_retry_moves_to_dead_at_attempt_cap(self):
        self.assertEqual(
            validate_retry(OutboxState.LEASED, self.lease, self.lease, max_attempts=2),
            OutboxState.DEAD,
        )

    def test_retry_rejects_stale_lease_and_bad_attempt_cap(self):
        stale = OutboxLease("job-created:job-1", "worker-old", 6, 1)
        with self.assertRaises(OutboxContractError):
            validate_retry(OutboxState.LEASED, stale, self.lease, max_attempts=3)
        with self.assertRaises(OutboxContractError):
            validate_retry(OutboxState.LEASED, self.lease, self.lease, max_attempts=True)

    def test_event_key_replay_must_match_identity(self):
        identity = OutboxIdentity("job-1", "generation.requested", "job-1:requested")
        self.assertFalse(validate_event_replay(identity, None))
        self.assertTrue(validate_event_replay(identity, identity))
        changed = OutboxIdentity("job-2", "generation.requested", "job-1:requested")
        with self.assertRaises(OutboxContractError):
            validate_event_replay(changed, identity)

    def test_lease_counters_reject_bool_and_non_integer_values(self):
        for token, attempt in ((True, 1), (1, False), ("7", 2), (7, "2")):
            with self.assertRaises(OutboxContractError):
                OutboxLease("event-1", "worker-a", token, attempt)


if __name__ == "__main__":
    unittest.main()
