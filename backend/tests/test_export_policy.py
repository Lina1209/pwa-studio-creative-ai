import unittest

from app.services.export_policy import evaluate_export


class ExportPolicyTests(unittest.TestCase):
    def test_standard_mp3_and_mp4_are_included_without_extra_export_credits(self):
        for kind, fmt in (("audio", "mp3"), ("video", "mp4")):
            decision = evaluate_export(
                kind, fmt, has_active_subscription=False, provider_supports_format=True,
            )
            self.assertTrue(decision.allowed)
            self.assertEqual(decision.additional_export_credits, 0)
            self.assertTrue(decision.generation_credits_are_separate)

    def test_premium_formats_require_subscription(self):
        for kind, fmt in (("audio", "wav"), ("audio", "flac"), ("audio", "stems"),
                          ("video", "mp4_pro"), ("video", "high_bitrate_mp4")):
            decision = evaluate_export(
                kind, fmt, has_active_subscription=False, provider_supports_format=True,
            )
            self.assertFalse(decision.allowed)
            self.assertEqual(decision.reason, "subscription_required")

    def test_subscription_does_not_override_provider_capabilities(self):
        decision = evaluate_export(
            "audio", "flac", has_active_subscription=True, provider_supports_format=False,
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "provider_format_unavailable")

    def test_unknown_formats_fail_closed(self):
        decision = evaluate_export(
            "audio", "uncompressed_magic", has_active_subscription=True,
            provider_supports_format=True,
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "unsupported_export_format")


if __name__ == "__main__":
    unittest.main()
