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



class CustomerCreditContractTests(unittest.TestCase):
    def setUp(self):
        from app.services.generation_admission_contract import (
            CustomerCreditBalance, CustomerCreditQuote, CustomerPriceSnapshot,
        )
        self.Balance = CustomerCreditBalance
        self.Quote = CustomerCreditQuote
        self.Snapshot = CustomerPriceSnapshot
        self.snapshot = self.Snapshot("tariff-v1", 1, "CREDIT", "policy-digest-v1")
        self.quote = self.Quote(
            "credit-quote-1", "owner-1", "fingerprint-1", self.snapshot,
            12, datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        self.balance = self.Balance(30, 0, 0)

    def reserve(self):
        from app.services.generation_admission_contract import reserve_customer_credits
        return reserve_customer_credits(
            owner_id="owner-1", idempotency_key="idem-1",
            request_fingerprint_value="fingerprint-1", quote=self.quote,
            balance=self.balance, now=datetime.now(timezone.utc),
        )

    def test_reservation_moves_available_to_held(self):
        hold, balance, created = self.reserve()
        self.assertTrue(created)
        self.assertEqual((balance.available, balance.held, balance.captured), (18, 12, 0))
        self.assertEqual(hold.price_snapshot_version, 1)

    def test_exact_replay_does_not_reserve_twice(self):
        from app.services.generation_admission_contract import reserve_customer_credits
        hold, balance, _ = self.reserve()
        replay, after, created = reserve_customer_credits(
            owner_id="owner-1", idempotency_key="idem-1",
            request_fingerprint_value="fingerprint-1", quote=self.quote,
            balance=balance, now=datetime.now(timezone.utc), existing=hold,
        )
        self.assertFalse(created)
        self.assertEqual(replay, hold)
        self.assertEqual(after, balance)

    def test_changed_tariff_snapshot_on_replay_is_rejected(self):
        from app.services.generation_admission_contract import (
            CustomerCreditError, reserve_customer_credits,
        )
        hold, balance, _ = self.reserve()
        changed = self.Quote(
            "credit-quote-1", "owner-1", "fingerprint-1",
            self.Snapshot("tariff-v2", 2, "CREDIT", "policy-digest-v2"),
            12, datetime.now(timezone.utc) + timedelta(minutes=5),
        )
        with self.assertRaises(CustomerCreditError):
            reserve_customer_credits(
                owner_id="owner-1", idempotency_key="idem-1",
                request_fingerprint_value="fingerprint-1", quote=changed,
                balance=balance, now=datetime.now(timezone.utc), existing=hold,
            )

    def test_insufficient_balance_and_expired_quote_fail_closed(self):
        from app.services.generation_admission_contract import (
            CustomerCreditError, reserve_customer_credits,
        )
        with self.assertRaises(CustomerCreditError):
            reserve_customer_credits(
                owner_id="owner-1", idempotency_key="idem-1",
                request_fingerprint_value="fingerprint-1", quote=self.quote,
                balance=self.Balance(11, 0, 0), now=datetime.now(timezone.utc),
            )
        expired = self.Quote(
            "expired", "owner-1", "fingerprint-1", self.snapshot, 1,
            datetime.now(timezone.utc) - timedelta(seconds=1),
        )
        with self.assertRaises(CustomerCreditError):
            reserve_customer_credits(
                owner_id="owner-1", idempotency_key="idem-1",
                request_fingerprint_value="fingerprint-1", quote=expired,
                balance=self.balance, now=datetime.now(timezone.utc),
            )

    def test_success_captures_actual_and_releases_unused(self):
        from app.services.generation_admission_contract import capture_customer_credits
        hold, reserved, _ = self.reserve()
        captured, final = capture_customer_credits(hold, reserved, 8)
        self.assertEqual(captured.state, HoldState.CAPTURED)
        self.assertEqual((final.available, final.held, final.captured), (22, 0, 8))
        replay, replay_balance = capture_customer_credits(captured, final, 8)
        self.assertEqual(replay, captured)
        self.assertEqual(replay_balance, final)

    def test_capture_above_hold_or_conflicting_replay_is_rejected(self):
        from app.services.generation_admission_contract import (
            CustomerCreditError, capture_customer_credits,
        )
        hold, reserved, _ = self.reserve()
        with self.assertRaises(CustomerCreditError):
            capture_customer_credits(hold, reserved, 13)
        captured, final = capture_customer_credits(hold, reserved, 8)
        with self.assertRaises(CustomerCreditError):
            capture_customer_credits(captured, final, 7)

    def test_preflight_failure_releases_all_held_credits(self):
        from app.services.generation_admission_contract import release_customer_credits
        hold, reserved, _ = self.reserve()
        released, final = release_customer_credits(hold, reserved)
        self.assertEqual(released.state, HoldState.RELEASED)
        self.assertEqual((final.available, final.held, final.captured), (30, 0, 0))
        replay, replay_balance = release_customer_credits(released, final)
        self.assertEqual(replay, released)
        self.assertEqual(replay_balance, final)

    def test_unknown_provider_outcome_keeps_hold(self):
        from app.services.generation_admission_contract import required_hold_state
        hold, reserved, _ = self.reserve()
        self.assertEqual(required_hold_state(JobState.UNKNOWN), HoldState.HELD)
        self.assertEqual(hold.state, HoldState.HELD)
        self.assertEqual((reserved.available, reserved.held), (18, 12))

    def test_bool_float_and_negative_capture_values_are_rejected(self):
        from app.services.generation_admission_contract import (
            CustomerCreditError, capture_customer_credits,
        )
        hold, reserved, _ = self.reserve()
        for invalid in (True, 1.5, -1):
            with self.subTest(invalid=invalid):
                with self.assertRaises(CustomerCreditError):
                    capture_customer_credits(hold, reserved, invalid)
