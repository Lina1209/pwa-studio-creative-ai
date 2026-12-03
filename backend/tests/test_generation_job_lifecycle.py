import unittest

from app.services.generation_job_lifecycle import (
    GenerationState,
    JobLifecycleError,
    SettlementRecord,
    WorkerLease,
    may_resubmit_after_ambiguous_submit,
    validate_settlement_replay,
    validate_transition,
    validate_worker_write,
)


class GenerationJobLifecycleTests(unittest.TestCase):
    def test_happy_path_transitions(self):
        path = [
            GenerationState.CREATED, GenerationState.RESERVED,
            GenerationState.QUEUED, GenerationState.SUBMITTING,
            GenerationState.SUBMITTED, GenerationState.RUNNING,
            GenerationState.COLLECTING, GenerationState.SUCCEEDED,
        ]
        for current, target in zip(path, path[1:]):
            validate_transition(current, target)

    def test_ambiguous_provider_outcome_requires_reconciliation(self):
        validate_transition(
            GenerationState.SUBMITTING, GenerationState.UNKNOWN_OUTCOME
        )
        validate_transition(
            GenerationState.UNKNOWN_OUTCOME,
            GenerationState.RECONCILIATION_REQUIRED,
        )
        self.assertFalse(may_resubmit_after_ambiguous_submit(
            GenerationState.UNKNOWN_OUTCOME
        ))
        self.assertFalse(may_resubmit_after_ambiguous_submit(
            GenerationState.RECONCILIATION_REQUIRED
        ))

    def test_no_transition_out_of_terminal_states(self):
        for terminal in (
            GenerationState.SUCCEEDED, GenerationState.FAILED,
            GenerationState.CANCELLED,
        ):
            with self.assertRaises(JobLifecycleError):
                validate_transition(terminal, GenerationState.QUEUED)

    def test_cancel_is_request_until_provider_confirms(self):
        validate_transition(
            GenerationState.RUNNING, GenerationState.CANCEL_REQUESTED
        )
        validate_transition(
            GenerationState.CANCEL_REQUESTED, GenerationState.CANCELLED
        )
        with self.assertRaises(JobLifecycleError):
            validate_transition(
                GenerationState.CANCEL_REQUESTED, GenerationState.SUCCEEDED
            )

    def test_stale_worker_fencing_token_is_rejected(self):
        old = WorkerLease("job-1", "worker-a", 4, 1)
        current = WorkerLease("job-1", "worker-b", 5, 2)
        with self.assertRaises(JobLifecycleError):
            validate_worker_write(old, current)
        validate_worker_write(current, current)

    def test_missing_lease_is_rejected(self):
        lease = WorkerLease("job-1", "worker-a", 1, 1)
        with self.assertRaises(JobLifecycleError):
            validate_worker_write(lease, None)

    def test_worker_lease_rejects_boolean_or_non_integer_counters(self):
        for token, attempt in ((True, 1), (1, False), ("2", 1), (1, "3")):
            with self.assertRaises(JobLifecycleError):
                WorkerLease("job-1", "worker-a", token, attempt)

    def test_exact_settlement_replay_is_idempotent(self):
        record = SettlementRecord("job-1", "settle-1", 1200, "capture")
        self.assertFalse(validate_settlement_replay(record, None))
        self.assertTrue(validate_settlement_replay(record, record))

    def test_changed_settlement_under_same_key_is_rejected(self):
        original = SettlementRecord("job-1", "settle-1", 1200, "capture")
        changed = SettlementRecord("job-1", "settle-1", 1300, "capture")
        with self.assertRaises(JobLifecycleError):
            validate_settlement_replay(changed, original)

    def test_invalid_settlement_is_rejected(self):
        for amount in (-1, True, "1200"):
            with self.assertRaises(JobLifecycleError):
                validate_settlement_replay(
                    SettlementRecord("job-1", "settle-1", amount, "capture"), None
                )


if __name__ == "__main__":
    unittest.main()
