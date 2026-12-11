from datetime import datetime, timedelta, timezone
from decimal import Decimal
from dataclasses import replace
import unittest

from app.services.creative_provider_contract import (
    CharacterSelection,
    CreativeRequest,
    MockCreativeProvider,
    MockCreativeWorkflow,
    OfflineWallet,
    OwnedAsset,
    ProviderQuote,
    WorkflowRejected,
)


def make_request(**changes):
    request = CreativeRequest(
        owner_id="owner-1",
        character=CharacterSelection("character-1", "owner-1", "portrait-1"),
        reference_asset=OwnedAsset("portrait-1", "owner-1", "image", "reference"),
        background_asset=OwnedAsset("set-1", "owner-1", "image", "background"),
        narration_text="Добро пожаловать в нашу студию.",
        voice_profile_id="creator-voice-1",
        output_format="9:16",
        idempotency_key="request-001",
    )
    return request.__class__(**{**request.__dict__, **changes})


class CreativeProviderContractTests(unittest.TestCase):
    def test_full_mock_workflow_creates_explicit_mock_output(self):
        wallet = OfflineWallet(balance_by_owner={"owner-1": 20})
        workflow = MockCreativeWorkflow(wallet=wallet)
        request = make_request()

        quote = workflow.quote(request)
        job = workflow.submit(request, quote)

        self.assertEqual(job.status, "completed_mock")
        self.assertEqual(job.output_asset["file_type"], "video/mp4")
        self.assertTrue(job.output_asset["metadata"]["not_real_generation"])
        self.assertEqual(job.output_asset["metadata"]["provider"], "offline-mock")
        self.assertEqual(wallet.balance_by_owner["owner-1"], 20)
        self.assertEqual(len(workflow.jobs_by_key), 1)

    def test_same_idempotency_key_and_payload_returns_same_job(self):
        workflow = MockCreativeWorkflow(wallet=OfflineWallet(balance_by_owner={"owner-1": 50}))
        request = make_request()
        quote = workflow.quote(request)

        first = workflow.submit(request, quote)
        second = workflow.submit(request, quote)

        self.assertEqual(first.job_id, second.job_id)
        self.assertEqual(len(workflow.jobs_by_key), 1)

    def test_idempotency_key_cannot_be_reused_for_different_payload(self):
        workflow = MockCreativeWorkflow(wallet=OfflineWallet(balance_by_owner={"owner-1": 50}))
        first_request = make_request()
        workflow.submit(first_request, workflow.quote(first_request))
        changed_request = make_request(narration_text="Другой текст.")

        with self.assertRaisesRegex(WorkflowRejected, "different request"):
            workflow.submit(changed_request, workflow.quote(changed_request))

    def test_cross_owner_asset_is_rejected(self):
        workflow = MockCreativeWorkflow()
        request = make_request(
            background_asset=OwnedAsset("foreign-set", "other-owner", "image", "background")
        )

        with self.assertRaisesRegex(WorkflowRejected, "does not belong"):
            workflow.quote(request)

    def test_non_visual_background_asset_is_rejected(self):
        workflow = MockCreativeWorkflow()
        request = make_request(
            background_asset=OwnedAsset("set-1", "owner-1", "audio", "background")
        )

        with self.assertRaisesRegex(WorkflowRejected, "must be an image or video"):
            workflow.quote(request)

    def test_non_image_character_reference_is_rejected(self):
        workflow = MockCreativeWorkflow()
        request = make_request(
            reference_asset=OwnedAsset("portrait-1", "owner-1", "audio", "reference")
        )

        with self.assertRaisesRegex(WorkflowRejected, "must be an image"):
            workflow.quote(request)

    def test_kati_voice_profile_cannot_be_assigned_to_user_character(self):
        workflow = MockCreativeWorkflow()
        request = make_request(voice_profile_id="kati-primary-voice")

        with self.assertRaisesRegex(WorkflowRejected, "Kati"):
            workflow.quote(request)

    def test_unverified_quote_fails_closed(self):
        workflow = MockCreativeWorkflow()
        request = make_request()
        quote = ProviderQuote(
            quote_id="unverified",
            provider="offline-mock",
            model="mock-model",
            amount_usd=Decimal("0.10"),
            currency="USD",
            verified=False,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
            price_source="fixture",
            request_fingerprint=request.fingerprint(),
        )

        with self.assertRaisesRegex(WorkflowRejected, "verified"):
            workflow.submit(request, quote)

    def test_expired_quote_fails_closed(self):
        workflow = MockCreativeWorkflow()
        request = make_request()
        quote = ProviderQuote(
            quote_id="expired",
            provider="offline-mock",
            model="mock-model",
            amount_usd=Decimal("0.10"),
            currency="USD",
            verified=True,
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
            price_source="fixture",
            request_fingerprint=request.fingerprint(),
        )

        with self.assertRaisesRegex(WorkflowRejected, "fresh verified quote"):
            workflow.submit(request, quote)

    def test_insufficient_mock_credits_blocks_before_provider_submit(self):
        wallet = OfflineWallet(balance_by_owner={"owner-1": 1})
        workflow = MockCreativeWorkflow(wallet=wallet)
        request = make_request()
        quote = ProviderQuote(
            quote_id="costed",
            provider="offline-mock",
            model="mock-model",
            amount_usd=Decimal("0.10"),
            currency="USD",
            verified=True,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
            price_source="offline_test_fixture",
            request_fingerprint=request.fingerprint(),
        )

        with self.assertRaisesRegex(WorkflowRejected, "Insufficient mock credits"):
            workflow.submit(request, quote)

        self.assertEqual(wallet.balance_by_owner["owner-1"], 1)

    def test_quote_cannot_be_reused_for_different_creative_request(self):
        workflow = MockCreativeWorkflow(wallet=OfflineWallet(balance_by_owner={"owner-1": 50}))
        original = make_request()
        quote = workflow.quote(original)
        changed = make_request(narration_text="Изменённый сценарий.")

        with self.assertRaisesRegex(WorkflowRejected, "does not match"):
            workflow.submit(changed, quote)


    def test_provider_exception_releases_mock_reservation(self):
        class FailingProvider(MockCreativeProvider):
            def submit(self, request, quote):
                raise RuntimeError("simulated offline provider failure")

        wallet = OfflineWallet(balance_by_owner={"owner-1": 20})
        workflow = MockCreativeWorkflow(provider=FailingProvider(), wallet=wallet)
        request = make_request()
        quote = replace(workflow.quote(request), amount_usd=Decimal("0.10"))

        with self.assertRaisesRegex(RuntimeError, "simulated offline provider failure"):
            workflow.submit(request, quote)

        self.assertEqual(wallet.balance_by_owner["owner-1"], 20)
        self.assertEqual(wallet.reservations, {})
        self.assertEqual(workflow.jobs_by_key, {})

    def test_invalid_provider_result_releases_mock_reservation(self):
        class IncompleteProvider(MockCreativeProvider):
            def submit(self, request, quote):
                return {"status": "failed", "output": None}

        wallet = OfflineWallet(balance_by_owner={"owner-1": 20})
        workflow = MockCreativeWorkflow(provider=IncompleteProvider(), wallet=wallet)
        request = make_request()
        quote = replace(workflow.quote(request), amount_usd=Decimal("0.10"))

        with self.assertRaisesRegex(WorkflowRejected, "completed output"):
            workflow.submit(request, quote)

        self.assertEqual(wallet.balance_by_owner["owner-1"], 20)
        self.assertEqual(wallet.reservations, {})
        self.assertEqual(workflow.jobs_by_key, {})


    def test_non_audio_narration_asset_is_rejected(self):
        workflow = MockCreativeWorkflow()
        request = make_request(
            narration_asset=OwnedAsset("narration-1", "owner-1", "image", "voice")
        )

        with self.assertRaisesRegex(WorkflowRejected, "must be an audio file"):
            workflow.quote(request)

    def test_quote_without_price_provenance_fails_closed(self):
        workflow = MockCreativeWorkflow()
        request = make_request()
        quote = replace(workflow.quote(request), price_source="")

        with self.assertRaisesRegex(WorkflowRejected, "price provenance"):
            workflow.submit(request, quote)


    def test_non_finite_quote_amount_fails_closed(self):
        class NonFiniteQuoteProvider(MockCreativeProvider):
            def quote(self, request):
                return replace(
                    super().quote(request),
                    amount_usd=Decimal("NaN"),
                )

        workflow = MockCreativeWorkflow(provider=NonFiniteQuoteProvider())
        with self.assertRaisesRegex(WorkflowRejected, "invalid provider quote"):
            workflow.quote(make_request())


    def test_wallet_cannot_release_another_owners_reservation(self):
        wallet = OfflineWallet(balance_by_owner={"owner-1": 10, "owner-2": 3})
        wallet.reserve("owner-1", "reservation-1", 7)

        with self.assertRaisesRegex(WorkflowRejected, "different owner"):
            wallet.release("owner-2", "reservation-1")

        self.assertEqual(wallet.balance_by_owner["owner-1"], 3)
        self.assertEqual(wallet.balance_by_owner["owner-2"], 3)
        self.assertEqual(wallet.reservations["reservation-1"], ("owner-1", 7))
        self.assertEqual(wallet.release("owner-1", "reservation-1"), 7)
        self.assertEqual(wallet.balance_by_owner["owner-1"], 10)

    def test_quote_is_single_use_across_different_idempotency_keys(self):
        wallet = OfflineWallet(balance_by_owner={"owner-1": 50})
        workflow = MockCreativeWorkflow(wallet=wallet)
        request = make_request()
        quote = replace(workflow.quote(request), amount_usd=Decimal("0.10"))
        first = workflow.submit(request, quote)
        second_request = make_request(idempotency_key="request-002")

        with self.assertRaisesRegex(WorkflowRejected, "already been consumed"):
            workflow.submit(second_request, quote)

        self.assertEqual(len(workflow.jobs_by_key), 1)
        self.assertEqual(wallet.balance_by_owner["owner-1"], 40)
        self.assertEqual(len(wallet.reservations), 1)
        self.assertEqual(first.status, "completed_mock")

    def test_concurrent_duplicate_submit_is_atomic(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Lock

        class CountingProvider(MockCreativeProvider):
            def __init__(self):
                self.calls = 0
                self.calls_lock = Lock()

            def submit(self, request, quote):
                with self.calls_lock:
                    self.calls += 1
                return super().submit(request, quote)

        provider = CountingProvider()
        wallet = OfflineWallet(balance_by_owner={"owner-1": 50})
        workflow = MockCreativeWorkflow(provider=provider, wallet=wallet)
        request = make_request()
        quote = replace(workflow.quote(request), amount_usd=Decimal("0.10"))

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: workflow.submit(request, quote), range(2)))

        self.assertEqual(results[0].job_id, results[1].job_id)
        self.assertEqual(provider.calls, 1)
        self.assertEqual(len(workflow.jobs_by_key), 1)
        self.assertEqual(wallet.balance_by_owner["owner-1"], 40)
        self.assertEqual(len(wallet.reservations), 1)


if __name__ == "__main__":
    unittest.main()
