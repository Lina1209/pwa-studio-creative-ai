from pathlib import Path
import unittest


class AiIdempotencyFrontendContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app_js = (Path(__file__).resolve().parents[2] / "app.js").read_text(encoding="utf-8")

    def test_ai_helper_generates_secure_key_and_reuses_it_for_one_retry(self):
        source = self.app_js
        self.assertIn("const apiRequestWithIdempotency = async (path, options = {}) =>", source)
        self.assertIn('"Idempotency-Key": idempotencyKey', source)
        self.assertIn("attempt > 0 || !(error instanceof TypeError)", source)
        self.assertIn("return await apiRequest(path, requestOptions)", source)

    def test_all_chat_and_prompt_routes_use_idempotency_helper(self):
        source = self.app_js
        self.assertNotRegex(source, r'apiRequest\(\s*["\']\/api\/(?:chat|prompts)')
        self.assertGreaterEqual(source.count('apiRequestWithIdempotency("/api/chat"'), 3)
        self.assertIn('apiRequestWithIdempotency("/api/prompts"', source)

    def test_helper_does_not_persist_prompt_or_request_body(self):
        source = self.app_js
        start = source.index("const apiRequestWithIdempotency")
        end = source.index("\n  };", start) + 5
        helper = source[start:end]
        self.assertNotIn("localStorage", helper)
        self.assertNotIn("sessionStorage", helper)


if __name__ == "__main__":
    unittest.main()
