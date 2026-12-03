from __future__ import annotations

import unittest

from app.services.provider_contract import (
    Modality,
    ProviderContractError,
    ProviderModel,
    ProviderRegistry,
    ProviderUnavailable,
    UsageMeasurement,
    UsageUnit,
)


class ProviderContractTests(unittest.TestCase):
    def test_disabled_model_is_not_resolvable_or_public(self):
        model = ProviderModel(
            provider="example", model="image-v1", modality=Modality.IMAGE,
            version="2026-01", enabled=False,
        )
        registry = ProviderRegistry((model,))
        with self.assertRaises(ProviderUnavailable):
            registry.resolve("example", "image-v1")
        self.assertEqual(registry.public_capabilities(), ())

    def test_only_explicitly_enabled_models_are_public(self):
        enabled = ProviderModel(
            provider="example", model="speech-v2", modality=Modality.SPEECH,
            version="2026-02", enabled=True,
        )
        disabled = ProviderModel(
            provider="example", model="video-v1", modality=Modality.VIDEO,
            version="2026-01", enabled=False,
        )
        registry = ProviderRegistry((disabled, enabled))
        self.assertEqual(registry.resolve("example", "speech-v2"), enabled)
        self.assertEqual(registry.public_capabilities(), (enabled,))

    def test_duplicate_provider_model_pair_is_rejected(self):
        entry = ProviderModel(
            provider="example", model="text-v1", modality=Modality.TEXT,
            version="v1",
        )
        with self.assertRaises(ProviderContractError):
            ProviderRegistry((entry, entry))

    def test_async_model_requires_status_lookup(self):
        with self.assertRaises(ProviderContractError):
            ProviderModel(
                provider="example", model="video-v1", modality=Modality.VIDEO,
                version="v1", asynchronous=True,
            )

    def test_cancel_requires_async_job(self):
        with self.assertRaises(ProviderContractError):
            ProviderModel(
                provider="example", model="text-v1", modality=Modality.TEXT,
                version="v1", supports_cancel=True,
            )

    def test_usage_is_typed_and_does_not_coerce_boolean_to_integer(self):
        with self.assertRaises(ProviderContractError):
            UsageMeasurement({UsageUnit.IMAGES: True}, source="provider")

    def test_cached_tokens_must_be_subset_of_input(self):
        with self.assertRaises(ProviderContractError):
            UsageMeasurement(
                {
                    UsageUnit.INPUT_TOKENS: 100,
                    UsageUnit.CACHED_INPUT_TOKENS: 101,
                },
                source="provider",
            )

    def test_multimodal_units_remain_distinct(self):
        usage = UsageMeasurement(
            {
                UsageUnit.IMAGES: 2,
                UsageUnit.VIDEO_SECONDS: 12,
                UsageUnit.AUDIO_SECONDS: 8,
            },
            source="provider_report",
        )
        self.assertEqual(usage.values[UsageUnit.IMAGES], 2)
        self.assertEqual(usage.values[UsageUnit.VIDEO_SECONDS], 12)
        self.assertNotIn(UsageUnit.OUTPUT_TOKENS, usage.values)


if __name__ == "__main__":
    unittest.main()
