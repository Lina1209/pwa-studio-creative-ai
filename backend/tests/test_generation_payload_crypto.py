import base64
import unittest

from app.services.generation_payload_crypto import (
    EncryptedGenerationPayload,
    GenerationPayloadCryptoError,
    decode_generation_payload_key,
    decrypt_generation_payload,
    encrypt_generation_payload,
)


class GenerationPayloadCryptoTests(unittest.TestCase):
    def setUp(self):
        self.key = bytes(range(32))
        self.identity = dict(
            job_id="job-1", owner_id="owner-1", provider="provider-a",
            model="image-v1", modality="image",
        )
        self.payload = {"prompt": "cafe\u0301 at sunrise", "options": {"width": 1024}}

    def test_round_trip_and_unicode_normalization(self):
        encrypted = encrypt_generation_payload(self.payload, key=self.key, **self.identity)
        restored = decrypt_generation_payload(encrypted, key=self.key, **self.identity)
        self.assertEqual(restored["prompt"], "café at sunrise")
        self.assertEqual(restored["options"], {"width": 1024})

    def test_identity_binding_prevents_cross_job_or_cross_owner_decryption(self):
        encrypted = encrypt_generation_payload(self.payload, key=self.key, **self.identity)
        for changed in (
            {"job_id": "job-2"},
            {"owner_id": "owner-2"},
            {"provider": "provider-b"},
            {"model": "video-v2"},
            {"modality": "video"},
        ):
            identity = {**self.identity, **changed}
            with self.subTest(changed=changed), self.assertRaises(GenerationPayloadCryptoError):
                decrypt_generation_payload(encrypted, key=self.key, **identity)

    def test_wrong_key_and_tampering_fail_closed(self):
        encrypted = encrypt_generation_payload(self.payload, key=self.key, **self.identity)
        with self.assertRaises(GenerationPayloadCryptoError):
            decrypt_generation_payload(encrypted, key=b"x" * 32, **self.identity)
        tampered = EncryptedGenerationPayload(
            version=1, nonce=encrypted.nonce,
            ciphertext=encrypted.ciphertext[:-1] + bytes([encrypted.ciphertext[-1] ^ 1]),
        )
        with self.assertRaises(GenerationPayloadCryptoError):
            decrypt_generation_payload(tampered, key=self.key, **self.identity)

    def test_key_decoder_requires_exactly_32_bytes(self):
        encoded = base64.b64encode(self.key).decode("ascii")
        self.assertEqual(decode_generation_payload_key(encoded), self.key)
        for invalid in ("", "not-base64", base64.b64encode(b"short").decode("ascii")):
            with self.subTest(invalid=invalid), self.assertRaises(GenerationPayloadCryptoError):
                decode_generation_payload_key(invalid)

    def test_non_json_values_are_rejected(self):
        with self.assertRaises(GenerationPayloadCryptoError):
            encrypt_generation_payload({"bad": object()}, key=self.key, **self.identity)
        with self.assertRaises(GenerationPayloadCryptoError):
            encrypt_generation_payload({"bad": float("nan")}, key=self.key, **self.identity)


if __name__ == "__main__":
    unittest.main()
