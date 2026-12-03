from datetime import datetime, timedelta, timezone
import unittest

from app.services.customer_tariff_catalog import TariffSnapshot, TariffUnitRate
from app.services.customer_tariff_wallet_bridge import bind_tariff_quote_to_customer_credits
from app.services.generation_admission_contract import CustomerCreditBalance
from app.services.generation_job_lifecycle import GenerationState
from app.services.outbox_worker_contract import OutboxState
from app.services.atomic_generation_admission import (
    AtomicGenerationAdmissionError, admit_generation_atomically,
)
from app.services.provider_contract import UsageMeasurement, UsageUnit


class AtomicGenerationAdmissionTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        self.snapshot = TariffSnapshot("studio", 3, "2026-12-03", (
            TariffUnitRate(UsageUnit.IMAGES, "0.02", 4),
        ))
        self.usage = UsageMeasurement({UsageUnit.IMAGES: 2}, "measured_provider_usage")
        self.quote = bind_tariff_quote_to_customer_credits(
            owner_id="owner-1", quote_id="quote-1", request_fingerprint="b" * 64,
            usage=self.usage, snapshot=self.snapshot,
            expires_at=self.now + timedelta(minutes=5))
        self.args = dict(
            owner_id="owner-1", idempotency_key="request-1",
            request_fingerprint="b" * 64, job_id="job-1",
            outbox_event_key="event-1", bound_quote=self.quote,
            balance=CustomerCreditBalance(20_000_000, 0, 0), now=self.now)

    def test_admission_creates_job_hold_and_outbox_as_one_bundle(self):
        bundle, created = admit_generation_atomically(**self.args)
        self.assertTrue(created)
        self.assertEqual(bundle.job.state, GenerationState.QUEUED)
        self.assertEqual(bundle.hold.held_credits, 8_000_000)
        self.assertEqual(bundle.balance_after, CustomerCreditBalance(12_000_000, 8_000_000, 0))
        self.assertEqual(bundle.outbox.state, OutboxState.PENDING)
        self.assertEqual(bundle.outbox.identity.job_id, bundle.job.job_id)

    def test_exact_replay_returns_same_bundle_without_second_reservation(self):
        bundle, _ = admit_generation_atomically(**self.args)
        replay_args = dict(self.args)
        replay_args["balance"] = bundle.balance_after
        replay, created = admit_generation_atomically(**replay_args, existing=bundle)
        self.assertFalse(created)
        self.assertEqual(replay, bundle)
        self.assertEqual(replay.balance_after, CustomerCreditBalance(12_000_000, 8_000_000, 0))

    def test_changed_job_or_outbox_identity_rejected(self):
        bundle, _ = admit_generation_atomically(**self.args)
        for field, value in (("job_id", "job-2"), ("outbox_event_key", "event-2")):
            changed = dict(self.args)
            changed[field] = value
            with self.assertRaises(AtomicGenerationAdmissionError):
                admit_generation_atomically(**changed, existing=bundle)

    def test_changed_tariff_policy_digest_rejected_even_same_version_and_price(self):
        bundle, _ = admit_generation_atomically(**self.args)
        changed_snapshot = TariffSnapshot("studio", 3, "2026-12-03", (
            TariffUnitRate(UsageUnit.IMAGES, "0.02", 4),
            TariffUnitRate(UsageUnit.VIDEO_SECONDS, "0.01", 1),
        ))
        changed_quote = bind_tariff_quote_to_customer_credits(
            owner_id="owner-1", quote_id="quote-1", request_fingerprint="b" * 64,
            usage=self.usage, snapshot=changed_snapshot,
            expires_at=self.now + timedelta(minutes=5))
        changed = dict(self.args)
        changed["bound_quote"] = changed_quote
        with self.assertRaises(AtomicGenerationAdmissionError):
            admit_generation_atomically(**changed, existing=bundle)

    def test_quote_owner_or_request_mismatch_rejected(self):
        changed = dict(self.args)
        changed["request_fingerprint"] = "c" * 64
        with self.assertRaises(AtomicGenerationAdmissionError):
            admit_generation_atomically(**changed)

if __name__ == "__main__":
    unittest.main()
