import unittest

from app.core.config import Settings
from app.services.encrypted_generation_payload_loader import (
    EncryptedGenerationPayloadRecord, GenerationPayloadLoadError,
)
from app.services.supabase_encrypted_generation_payload_fetcher import (
    SupabaseEncryptedGenerationPayloadFetcher,
)


class SupabaseEncryptedGenerationPayloadFetcherTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.row = {
            "job_id": "job-1", "owner_id": "owner-1", "provider": "deepseek",
            "model": "chat-v1", "modality": "text", "encryption_version": 1,
            "nonce_base64": "AQEBAQEBAQEBAQEB", "ciphertext_base64": "AgICAgICAgICAgICAgICAg==",
        }

    def make_fetcher(self, response):
        def rpc(name, payload):
            self.calls.append((name, payload))
            if isinstance(response, Exception):
                raise response
            return response
        return SupabaseEncryptedGenerationPayloadFetcher(
            Settings(supabase_url="https://example.supabase.co",
                     supabase_service_role_key="server-only-test-key"),
            rpc_call=rpc,
        )

    def test_fetch_maps_only_expected_service_rpc_record(self):
        fetcher = self.make_fetcher([self.row])
        record = fetcher("job-1")
        self.assertEqual(record, EncryptedGenerationPayloadRecord(
            job_id="job-1", owner_id="owner-1", provider="deepseek",
            model="chat-v1", modality="text", encryption_version=1,
            nonce_b64=self.row["nonce_base64"],
            ciphertext_b64=self.row["ciphertext_base64"],
        ))
        self.assertEqual(self.calls, [(
            "fetch_generation_job_encrypted_payload", {"p_job_id": "job-1"}
        )])

    def test_rejects_wrong_identity_or_malformed_response(self):
        wrong = dict(self.row, job_id="other-job")
        with self.assertRaises(GenerationPayloadLoadError):
            self.make_fetcher([wrong])("job-1")
        for malformed in (None, [], [self.row, self.row], ["not-a-row"]):
            with self.subTest(malformed=malformed):
                with self.assertRaises(GenerationPayloadLoadError):
                    self.make_fetcher(malformed)("job-1")

    def test_rejects_boolean_version_and_incomplete_record(self):
        with self.assertRaises(GenerationPayloadLoadError):
            self.make_fetcher([dict(self.row, encryption_version=True)])("job-1")
        incomplete = dict(self.row)
        del incomplete["ciphertext_base64"]
        with self.assertRaises(GenerationPayloadLoadError):
            self.make_fetcher([incomplete])("job-1")

    def test_transport_errors_are_normalized_without_details(self):
        with self.assertRaisesRegex(GenerationPayloadLoadError, "RPC fetch failed"):
            self.make_fetcher(OSError("secret transport details"))("job-1")

    def test_empty_job_identity_fails_before_rpc(self):
        fetcher = self.make_fetcher([self.row])
        with self.assertRaises(GenerationPayloadLoadError):
            fetcher(" ")
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
