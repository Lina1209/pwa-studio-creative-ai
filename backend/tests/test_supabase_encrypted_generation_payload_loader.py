from __future__ import annotations

import base64
import unittest

from app.core.config import Settings
from app.services.encrypted_generation_payload_loader import GenerationPayloadLoadError
from app.services.generation_payload_crypto import encrypt_generation_payload
from app.services.provider_contract import Modality
from app.services.supabase_encrypted_generation_payload_loader import (
    build_supabase_encrypted_generation_payload_loader,
)


class SupabaseEncryptedGenerationPayloadLoaderFactoryTests(unittest.TestCase):
    def test_factory_fails_closed_without_dedicated_key(self):
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
        )
        with self.assertRaisesRegex(GenerationPayloadLoadError, "key is not configured"):
            build_supabase_encrypted_generation_payload_loader(
                settings, rpc_call=lambda _name, _payload: []
            )

    def test_factory_wires_rpc_fetcher_and_decrypts_payload(self):
        key = bytes(range(32))
        encoded_key = base64.b64encode(key).decode("ascii")
        job_id = "job-123"
        owner_id = "owner-456"
        provider = "test-provider"
        model = "image-v1"
        modality = Modality.IMAGE.value
        encrypted = encrypt_generation_payload(
            {
                "request_id": "request-789",
                "prompt": "A small red boat on a quiet lake",
                "parameters": {"size": "1024x1024"},
            },
            key=key,
            job_id=job_id,
            owner_id=owner_id,
            provider=provider,
            model=model,
            modality=modality,
        )
        row = {
            "job_id": job_id,
            "owner_id": owner_id,
            "provider": provider,
            "model": model,
            "modality": modality,
            "encryption_version": encrypted.version,
            "nonce_base64": base64.b64encode(encrypted.nonce).decode("ascii"),
            "ciphertext_base64": base64.b64encode(encrypted.ciphertext).decode("ascii"),
        }
        calls = []

        def rpc(name, payload):
            calls.append((name, payload))
            return [row]

        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
            generation_payload_encryption_key=encoded_key,
        )
        loader = build_supabase_encrypted_generation_payload_loader(
            settings, rpc_call=rpc
        )
        envelope = loader(job_id)

        self.assertEqual(calls, [(
            "fetch_generation_job_encrypted_payload",
            {"p_job_id": job_id},
        )])
        self.assertEqual(envelope.job_id, job_id)
        self.assertEqual(envelope.provider, provider)
        self.assertEqual(envelope.request.prompt, "A small red boat on a quiet lake")
        self.assertEqual(envelope.request.parameters, {"size": "1024x1024"})

    def test_factory_rejects_malformed_key_before_rpc(self):
        calls = []
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="server-only-test-key",
            generation_payload_encryption_key="not-base64",
        )
        with self.assertRaisesRegex(GenerationPayloadLoadError, "encryption is unavailable"):
            build_supabase_encrypted_generation_payload_loader(
                settings,
                rpc_call=lambda name, payload: calls.append((name, payload)),
            )
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
