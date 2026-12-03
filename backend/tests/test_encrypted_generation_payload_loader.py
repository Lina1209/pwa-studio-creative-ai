from __future__ import annotations

import base64
import os
import unittest

from app.services.encrypted_generation_payload_loader import (
    EncryptedGenerationPayloadLoader,
    EncryptedGenerationPayloadRecord,
    GenerationPayloadLoadError,
)
from app.services.generation_payload_crypto import encrypt_generation_payload
from app.services.provider_contract import Modality


JOB = "job-0001"
OWNER = "owner-0001"
PROVIDER = "provider-x"
MODEL = "model-y"
KEY = os.urandom(32)
KEY_B64 = base64.b64encode(KEY).decode("ascii")


def record_for(*, job_id: str = JOB, owner_id: str = OWNER, payload=None):
    encrypted = encrypt_generation_payload(
        payload or {
            "request_id": "request-0001",
            "prompt": "A quiet mountain lake at sunrise",
            "parameters": {"size": "1024x1024", "steps": 20},
        },
        key=KEY,
        job_id=job_id,
        owner_id=owner_id,
        provider=PROVIDER,
        model=MODEL,
        modality=Modality.IMAGE.value,
    )
    return EncryptedGenerationPayloadRecord(
        job_id=job_id,
        owner_id=owner_id,
        provider=PROVIDER,
        model=MODEL,
        modality=Modality.IMAGE.value,
        encryption_version=encrypted.version,
        nonce_b64=base64.b64encode(encrypted.nonce).decode("ascii"),
        ciphertext_b64=base64.b64encode(encrypted.ciphertext).decode("ascii"),
    )


class EncryptedGenerationPayloadLoaderTests(unittest.TestCase):
    def test_loader_decrypts_and_builds_provider_request(self):
        record = record_for()
        loader = EncryptedGenerationPayloadLoader(
            encoded_key=KEY_B64,
            fetch_record=lambda requested_job: record if requested_job == JOB else None,
        )

        envelope = loader(JOB)

        self.assertEqual(envelope.job_id, JOB)
        self.assertEqual(envelope.provider, PROVIDER)
        self.assertEqual(envelope.model, MODEL)
        self.assertIs(envelope.request.modality, Modality.IMAGE)
        self.assertEqual(envelope.request.request_id, "request-0001")
        self.assertEqual(envelope.request.prompt, "A quiet mountain lake at sunrise")
        self.assertEqual(envelope.request.parameters, {"size": "1024x1024", "steps": 20})

    def test_loader_rejects_record_for_another_job(self):
        record = record_for(job_id="job-other")
        loader = EncryptedGenerationPayloadLoader(encoded_key=KEY_B64, fetch_record=lambda _: record)

        with self.assertRaisesRegex(GenerationPayloadLoadError, "identity mismatch"):
            loader(JOB)

    def test_loader_fails_closed_when_ciphertext_is_missing(self):
        record = record_for()
        missing = EncryptedGenerationPayloadRecord(
            job_id=record.job_id, owner_id=record.owner_id, provider=record.provider,
            model=record.model, modality=record.modality,
            encryption_version=record.encryption_version, nonce_b64=record.nonce_b64,
            ciphertext_b64="",
        )
        loader = EncryptedGenerationPayloadLoader(encoded_key=KEY_B64, fetch_record=lambda _: missing)

        with self.assertRaisesRegex(GenerationPayloadLoadError, "ciphertext is missing"):
            loader(JOB)

    def test_loader_rejects_ciphertext_bound_to_another_owner(self):
        record = record_for(owner_id="owner-other")
        forged = EncryptedGenerationPayloadRecord(
            job_id=record.job_id, owner_id=OWNER, provider=record.provider,
            model=record.model, modality=record.modality,
            encryption_version=record.encryption_version, nonce_b64=record.nonce_b64,
            ciphertext_b64=record.ciphertext_b64,
        )
        loader = EncryptedGenerationPayloadLoader(encoded_key=KEY_B64, fetch_record=lambda _: forged)

        with self.assertRaisesRegex(GenerationPayloadLoadError, "validation failed"):
            loader(JOB)

    def test_loader_rejects_missing_or_invalid_server_key(self):
        with self.assertRaisesRegex(GenerationPayloadLoadError, "encryption is unavailable"):
            EncryptedGenerationPayloadLoader(encoded_key="", fetch_record=lambda _: record_for())
        with self.assertRaisesRegex(GenerationPayloadLoadError, "encryption is unavailable"):
            EncryptedGenerationPayloadLoader(encoded_key="not-base64", fetch_record=lambda _: record_for())


if __name__ == "__main__":
    unittest.main()
