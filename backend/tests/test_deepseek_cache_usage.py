import unittest
from types import SimpleNamespace

from app.services.ai_service import _deepseek_cached_input_tokens


class DeepSeekCacheUsageTests(unittest.TestCase):
    def test_reads_official_hit_and_miss_fields(self):
        usage = {
            "prompt_tokens": 120,
            "prompt_cache_hit_tokens": 45,
            "prompt_cache_miss_tokens": 75,
        }
        self.assertEqual(_deepseek_cached_input_tokens(usage, 120), 45)

    def test_reads_litellm_normalized_cached_tokens(self):
        usage = SimpleNamespace(
            prompt_tokens_details=SimpleNamespace(cached_tokens=32)
        )
        self.assertEqual(_deepseek_cached_input_tokens(usage, 100), 32)

    def test_derives_hit_count_only_from_reported_miss_count(self):
        self.assertEqual(
            _deepseek_cached_input_tokens({"prompt_cache_miss_tokens": 68}, 100),
            32,
        )

    def test_preserves_a_real_zero_cache_hit(self):
        usage = {"prompt_cache_hit_tokens": 0, "prompt_cache_miss_tokens": 100}
        self.assertEqual(_deepseek_cached_input_tokens(usage, 100), 0)

    def test_unknown_or_inconsistent_breakdown_fails_closed(self):
        cases = (
            ({}, 100),
            ({"prompt_cache_hit_tokens": 80, "prompt_cache_miss_tokens": 30}, 100),
            ({"prompt_cache_hit_tokens": 101}, 100),
            ({"prompt_cache_miss_tokens": 101}, 100),
            ({"prompt_cache_hit_tokens": True}, 100),
            ({"prompt_cache_hit_tokens": 5}, None),
        )
        for usage, input_tokens in cases:
            with self.subTest(usage=usage, input_tokens=input_tokens):
                self.assertIsNone(_deepseek_cached_input_tokens(usage, input_tokens))


if __name__ == "__main__":
    unittest.main()
