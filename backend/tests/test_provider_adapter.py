from __future__ import annotations

import unittest

from app.services.provider_adapter import (
    GenerationProviderAdapter,
    ProviderJobStatus,
    ProviderOutput,
    ProviderRequest,
    ProviderStatus,
    ProviderSubmission,
)
from app.services.provider_contract import Modality


class FakeImageAdapter:
    """Deterministic test double: no HTTP, credentials, or external side effects."""

    def submit(self, request, *, idempotency_key):
        if request.modality is not Modality.IMAGE:
            raise ValueError("wrong modality")
        return ProviderSubmission("fake-job-1", ProviderJobStatus.ACCEPTED)

    def get_status(self, provider_job_id):
        return ProviderStatus(ProviderJobStatus.SUCCEEDED)

    def cancel(self, provider_job_id):
        return ProviderStatus(ProviderJobStatus.CANCELLED)

    def collect(self, provider_job_id):
        return ProviderOutput(b"fake-image-bytes", "image/png", "result.png")


class ProviderAdapterContractTests(unittest.TestCase):
    def test_fake_adapter_satisfies_worker_contract_without_network(self):
        adapter: GenerationProviderAdapter = FakeImageAdapter()
        request = ProviderRequest(
            request_id="req-1",
            modality=Modality.IMAGE,
            model="fake-image-v1",
            prompt="A harmless test image",
            parameters={"aspect_ratio": "1:1"},
        )
        submitted = adapter.submit(request, idempotency_key="idem-1")
        self.assertEqual(submitted.status, ProviderJobStatus.ACCEPTED)
        self.assertEqual(adapter.get_status(submitted.provider_job_id).status, ProviderJobStatus.SUCCEEDED)
        output = adapter.collect(submitted.provider_job_id)
        self.assertEqual(output.mime_type, "image/png")
        self.assertEqual(output.content, b"fake-image-bytes")

    def test_provider_request_requires_non_empty_prompt(self):
        with self.assertRaises(ValueError):
            ProviderRequest(
                request_id="req-1", modality=Modality.IMAGE, model="fake",
                prompt="  ", parameters={},
            )

    def test_output_requires_bytes(self):
        with self.assertRaises(ValueError):
            ProviderOutput(b"", "image/png")


if __name__ == "__main__":
    unittest.main()
