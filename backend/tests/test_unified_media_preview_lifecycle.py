from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class UnifiedMediaPreviewLifecycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "app.js").read_text(encoding="utf-8")
        start = cls.source.index("const loadUnifiedMedia = async")
        end = cls.source.index('$("#refreshUnifiedMedia")', start)
        cls.loader = cls.source[start:end]

    def test_unified_library_does_not_revoke_previews_owned_by_other_modules(self):
        self.assertNotIn("revokePrivatePreviews()", self.loader)
        self.assertIn("revokeUnifiedMediaPreviews()", self.loader)
        self.assertIn("unifiedMediaPreviewUrls.forEach(url =>", self.loader)
        self.assertIn("privatePreviewUrls.delete(url)", self.loader)

    def test_filter_reload_revokes_only_its_previous_blob_urls(self):
        self.assertIn("const loadVersion = ++unifiedMediaLoadVersion", self.loader)
        self.assertIn("unifiedMediaPreviewUrls.add(url)", self.loader)
        self.assertIn("unifiedMediaPreviewUrls.add(freshUrl)", self.loader)
        self.assertIn("unifiedMediaPreviewUrls.delete(oldUrl)", self.loader)

    def test_stale_filter_requests_cannot_replace_the_current_library(self):
        self.assertIn("loadVersion !== unifiedMediaLoadVersion", self.loader)
        self.assertIn("!card.isConnected || loadVersion !== unifiedMediaLoadVersion", self.loader)
        self.assertIn("if (loadVersion !== unifiedMediaLoadVersion) return", self.loader)
        self.assertIn("card.isConnected && loadVersion === unifiedMediaLoadVersion", self.loader)
        self.assertIn("!card.isConnected || loadVersion !== unifiedMediaLoadVersion || previewControllerVersion !== authContextVersion", self.loader)


if __name__ == "__main__":
    unittest.main()
