from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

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


def test_full_mock_workflow_creates_private_asset_metadata_without_network():
    wallet = OfflineWallet(balance_by_owner={"owner-1": 20})
    workflow = MockCreativeWorkflow(wallet=wallet)
    request = make_request()

    quote = workflow.quote(request)
    job = workflow.submit(request, quote)

    assert job.status == "completed_mock"
    assert job.output_asset["file_type"] == "video/mp4"
    assert job.output_asset["metadata"]["not_real_generation"] is True
    assert job.output_asset["metadata"]["provider"] == "offline-mock"
    assert wallet.balance_by_owner["owner-1"] == 20  # zero-cost mock quote
    assert len(workflow.jobs_by_key) == 1


def test_same_idempotency_key_and_payload_returns_same_job():
    workflow = MockCreativeWorkflow(wallet=OfflineWallet(balance_by_owner={"owner-1": 50}))
    request = make_request()
    quote = workflow.quote(request)

    first = workflow.submit(request, quote)
    second = workflow.submit(request, quote)

    assert first.job_id == second.job_id
    assert len(workflow.jobs_by_key) == 1


def test_idempotency_key_cannot_be_reused_for_different_payload():
    workflow = MockCreativeWorkflow(wallet=OfflineWallet(balance_by_owner={"owner-1": 50}))
    first_request = make_request()
    first = workflow.submit(first_request, workflow.quote(first_request))
    changed_request = make_request(narration_text="Другой текст.")

    with pytest.raises(WorkflowRejected, match="different request"):
        workflow.submit(changed_request, workflow.quote(changed_request))


def test_cross_owner_character_or_asset_is_rejected():
    workflow = MockCreativeWorkflow()
    request = make_request(background_asset=OwnedAsset("foreign-set", "other-owner", "image", "background"))

    with pytest.raises(WorkflowRejected, match="does not belong"):
        workflow.quote(request)


def test_non_image_character_reference_is_rejected():
    workflow = MockCreativeWorkflow()
    request = make_request(reference_asset=OwnedAsset("portrait-1", "owner-1", "audio", "reference"))

    with pytest.raises(WorkflowRejected, match="must be an image"):
        workflow.quote(request)


def test_kati_voice_profile_cannot_be_assigned_to_user_character():
    workflow = MockCreativeWorkflow()
    request = make_request(voice_profile_id="kati-primary-voice")

    with pytest.raises(WorkflowRejected, match="Kati"):
        workflow.quote(request)


def test_unverified_quote_fails_closed():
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

    with pytest.raises(WorkflowRejected, match="verified"):
        workflow.submit(request, quote)


def test_expired_quote_fails_closed():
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
    )

    with pytest.raises(WorkflowRejected, match="fresh verified quote"):
        workflow.submit(request, quote)


def test_insufficient_mock_credits_blocks_before_provider_submit():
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

    with pytest.raises(WorkflowRejected, match="Insufficient mock credits"):
        workflow.submit(request, quote)

    assert wallet.balance_by_owner["owner-1"] == 1



def test_quote_cannot_be_reused_for_a_different_creative_request():
    workflow = MockCreativeWorkflow(wallet=OfflineWallet(balance_by_owner={"owner-1": 50}))
    original = make_request()
    quote = workflow.quote(original)
    changed = make_request(narration_text="Изменённый сценарий.")

    with pytest.raises(WorkflowRejected, match="does not match"):
        workflow.submit(changed, quote)
