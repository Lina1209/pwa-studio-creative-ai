import base64
import pytest

from app.services.pixel_work_payload_crypto import (
    PixelWorkPayloadCryptoError, decrypt_pixel_work_payload, encrypt_pixel_work_payload,
)

KEY = base64.b64encode(b"z" * 32).decode("ascii")
IDENTITY = {
    "task_id": "22222222-2222-4222-8222-222222222222",
    "requester_id": "11111111-1111-4111-8111-111111111111",
    "budget_account_id": "studio-pixel-operating-account",
    "key_id": "pixel-v1",
}


def test_pixel_payload_round_trip_and_instruction_is_ciphertext_only():
    source = {"instruction": "private prompt", "task_kind": "research"}
    envelope = encrypt_pixel_work_payload(
        source, encoded_key=KEY, task_id=IDENTITY["task_id"],
        requester_id=IDENTITY["requester_id"],
        budget_account_id=IDENTITY["budget_account_id"], key_id=IDENTITY["key_id"],
    )
    assert "private prompt" not in str(envelope)
    assert decrypt_pixel_work_payload(
        envelope, encoded_key=KEY, task_id=IDENTITY["task_id"],
        requester_id=IDENTITY["requester_id"],
        budget_account_id=IDENTITY["budget_account_id"],
    ) == source


@pytest.mark.parametrize("field,value", [
    ("task_id", "33333333-3333-4333-8333-333333333333"),
    ("requester_id", "44444444-4444-4444-8444-444444444444"),
    ("budget_account_id", "another-account"),
])
def test_payload_authentication_binds_task_requester_and_account(field, value):
    envelope = encrypt_pixel_work_payload(
        {"instruction": "secret"}, encoded_key=KEY,
        task_id=IDENTITY["task_id"], requester_id=IDENTITY["requester_id"],
        budget_account_id=IDENTITY["budget_account_id"], key_id=IDENTITY["key_id"],
    )
    identity = dict(IDENTITY)
    identity[field] = value
    with pytest.raises(PixelWorkPayloadCryptoError):
        decrypt_pixel_work_payload(
            envelope, encoded_key=KEY, task_id=identity["task_id"],
            requester_id=identity["requester_id"],
            budget_account_id=identity["budget_account_id"],
        )


def test_invalid_encryption_key_fails_closed():
    with pytest.raises(PixelWorkPayloadCryptoError):
        encrypt_pixel_work_payload(
            {"instruction": "secret"}, encoded_key="not-base64",
            task_id=IDENTITY["task_id"], requester_id=IDENTITY["requester_id"],
            budget_account_id=IDENTITY["budget_account_id"], key_id=IDENTITY["key_id"],
        )



def test_ciphertext_tampering_is_rejected():
    envelope = encrypt_pixel_work_payload(
        {"instruction": "private"}, encoded_key=KEY,
        task_id=IDENTITY["task_id"], requester_id=IDENTITY["requester_id"],
        budget_account_id=IDENTITY["budget_account_id"], key_id=IDENTITY["key_id"],
    )
    envelope["ciphertext"] = envelope["ciphertext"][:-4] + "AAAA"
    with pytest.raises(PixelWorkPayloadCryptoError):
        decrypt_pixel_work_payload(
            envelope, encoded_key=KEY, task_id=IDENTITY["task_id"],
            requester_id=IDENTITY["requester_id"],
            budget_account_id=IDENTITY["budget_account_id"],
        )
