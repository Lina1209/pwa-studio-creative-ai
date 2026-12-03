from __future__ import annotations

import base64
import unittest

from app.core.config import Settings
from app.services.encrypted_generation_payload_loader import GenerationPayloadLoadError
from app.services.generation_payload_crypto import encrypt_generation_payload
from app.services.provider_contract import Modality
from app.services.supabase_generation_outbox_repository import (
    GenerationOutboxPersistenceError,
)
from app.services.supabase_generation_worker_composition import (
    build_supabase_generation_outbox_repository,
)


class SupabaseGenerationWorkerCompositionTests(unittest.TestCase):
    def test_composition_fails_closed_without_encryption_key(self):
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )
        with self.assertRaises(GenerationPayloadLoadError):
            build_supabase_generation_outbox_repository(
                settings, rpc_call=lambda _name, _payload: []
            )

    def test_repository_load_job_uses_encrypted_rpc_loader(self):
        key = bytes(range(32))
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
            generation_payload_encryption_key=base64.b64encode(key).decode("ascii"),
        )
        identity = {
            "job_id": "job-compose-1",
            "owner_id": "owner-compose-1",
            "provider": "test-provider",
            "model": "image-v1",
            "modality": Modality.IMAGE.value,
        }
        encrypted = encrypt_generation_payload(
            {
                "request_id": "request-compose-1",
                "prompt": "private composition test prompt",
                "parameters": {"aspect_ratio": "1:1"},
            },
            key=key,
            **identity,
        )
        record = {
            **identity,
            "encryption_version": encrypted.version,
            "nonce_base64": base64.b64encode(encrypted.nonce).decode("ascii"),
            "ciphertext_base64": base64.b64encode(encrypted.ciphertext).decode("ascii"),
        }
        calls = []

        def rpc(name, payload):
            calls.append((name, payload))
            if name == "fetch_generation_job_encrypted_payload":
                return [record]
            raise AssertionError(f"unexpected RPC in load-only test: {name}")

        repository = build_supabase_generation_outbox_repository(
            settings, rpc_call=rpc
        )
        job = repository.load_job(identity["job_id"])

        self.assertEqual(
            calls,
            [(
                "fetch_generation_job_encrypted_payload",
                {"p_job_id": identity["job_id"]},
            )],
        )
        self.assertEqual(job.job_id, identity["job_id"])
        self.assertEqual(job.request.prompt, "private composition test prompt")
        self.assertEqual(job.request.parameters, {"aspect_ratio": "1:1"})

    def test_missing_service_configuration_does_not_expose_payload(self):
        settings = Settings(
            generation_payload_encryption_key=base64.b64encode(bytes(range(32))).decode("ascii")
        )
        repository = build_supabase_generation_outbox_repository(
            settings, rpc_call=lambda _name, _payload: []
        )
        with self.assertRaises(GenerationOutboxPersistenceError):
            repository.claim(
                worker_id="test-worker",
                limit=1,
                lease_seconds=60,
                allow_expired_reclaim=False,
                event_type="generation.submit",
            )


if __name__ == "__main__":
    unittest.main()
