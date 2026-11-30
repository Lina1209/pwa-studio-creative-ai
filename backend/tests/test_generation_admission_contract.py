import unittest
from datetime import datetime, timedelta, timezone

from app.services.generation_admission_contract import (
    AdmissionError,
    ExistingAdmission,
    HoldState,
    JobState,
    Quote,
    RequestIdentity,
    request_fingerprint,
    required_hold_state,
    validate_admission,
    validate_job_transition,
)


class GenerationAdmissionContractTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.fingerprint = request_fingerprint(
            "image",
            "A cinematic lighthouse at dawn",
            {"aspect_ratio": "16:9", "size": "1K"},
            ["ref-b", "ref-a"],
        )
        self.identity = RequestIdentity("owner-1", "client-request-123", self.fingerprint)
        self.quote = Quote(
            "quote-1",
            "owner-1",
            self.fingerprint,
            self.now + timedelta(minutes=5),
            credits_to_hold=12,
            provider_budget_usd_micros=67000,
        )

    def test_fingerprint_is_stable_and_includes_reference_set(self):
        same = request_fingerprint(
            "IMAGE",
            "A cinematic lighthouse at dawn",
            {"size": "1K", "aspect_ratio": "16:9"},
            ["ref-a", "ref-b"],
        )
        changed = request_fingerprint(
            "image",
            "A cinematic lighthouse at dawn",
            {"aspect_ratio": "16:9", "size": "2K"},
            ["ref-a", "ref-b"],
        )
        self.assertEqual(self.fingerprint, same)
        self.assertNotEqual(self.fingerprint, changed)

    def test_fresh_matching_quote_reserves_both_ledgers(self):
        decision = validate_admission(self.identity, self.quote, now=self.now)
        self.assertIsNone(decision.replay_job_id)
        self.assertEqual(decision.credits_to_hold, 12)
        self.assertEqual(decision.provider_budget_usd_micros, 67000)

    def test_idempotent_retry_replays_existing_job_without_second_reservation(self):
        existing = ExistingAdmission(self.identity, "job-123")
        decision = validate_admission(
            self.identity, self.quote, now=self.now, existing=existing
        )
        self.assertEqual(decision.replay_job_id, "job-123")
        self.assertEqual(decision.credits_to_hold, 0)
        self.assertEqual(decision.provider_budget_usd_micros, 0)

    def test_same_idempotency_key_with_changed_request_is_rejected(self):
        existing_identity = RequestIdentity(
            "owner-1", "client-request-123", "different-fingerprint"
        )
        with self.assertRaises(AdmissionError):
            validate_admission(
                self.identity,
                self.quote,
                now=self.now,
                existing=ExistingAdmission(existing_identity, "job-123"),
            )

    def test_quote_from_another_owner_is_rejected(self):
        foreign = Quote(
            "quote-foreign", "owner-2", self.fingerprint,
            self.now + timedelta(minutes=5), 12, 67000
        )
        with self.assertRaises(AdmissionError):
            validate_admission(self.identity, foreign, now=self.now)

    def test_stale_or_mismatched_quote_is_rejected(self):
        expired = Quote(
            "quote-old", "owner-1", self.fingerprint,
            self.now - timedelta(seconds=1), 12, 67000
        )
        with self.assertRaises(AdmissionError):
            validate_admission(self.identity, expired, now=self.now)
        wrong_request = Quote(
            "quote-wrong", "owner-1", "wrong-fingerprint",
            self.now + timedelta(minutes=5), 12, 67000
        )
        with self.assertRaises(AdmissionError):
            validate_admission(self.identity, wrong_request, now=self.now)

    def test_negative_reservations_and_naive_timestamps_are_rejected(self):
        negative = Quote(
            "quote-negative", "owner-1", self.fingerprint,
            self.now + timedelta(minutes=5), -1, 67000
        )
        with self.assertRaises(AdmissionError):
            validate_admission(self.identity, negative, now=self.now)
        with self.assertRaises(AdmissionError):
            validate_admission(self.identity, self.quote, now=datetime.now())

    def test_unknown_provider_outcome_keeps_customer_and_provider_holds(self):
        self.assertEqual(required_hold_state(JobState.UNKNOWN), HoldState.HELD)
        self.assertEqual(required_hold_state(JobState.RECONCILING), HoldState.HELD)
        self.assertEqual(required_hold_state(JobState.SUCCEEDED), HoldState.CAPTURED)
        self.assertEqual(required_hold_state(JobState.FAILED), HoldState.RELEASED)

    def test_job_state_machine_blocks_unsafe_retry_transitions(self):
        validate_job_transition(JobState.ADMITTED, JobState.RUNNING)
        validate_job_transition(JobState.RUNNING, JobState.UNKNOWN)
        validate_job_transition(JobState.UNKNOWN, JobState.RECONCILING)
        with self.assertRaises(AdmissionError):
            validate_job_transition(JobState.UNKNOWN, JobState.RUNNING)
        with self.assertRaises(AdmissionError):
            validate_job_transition(JobState.SUCCEEDED, JobState.RUNNING)


if __name__ == "__main__":
    unittest.main()
