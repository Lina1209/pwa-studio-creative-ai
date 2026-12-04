from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


# Cloud project association is intentionally deferred until project persistence is available.
class PrivateMediaFrontendContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (ROOT / "index.html").read_text(encoding="utf-8")
        cls.js = (ROOT / "app.js").read_text(encoding="utf-8")

    def test_library_surface_has_authenticated_media_controls(self):
        for element_id in (
            "view-library", "mediaLibraryStatus", "mediaUploadInput",
            "mediaRefresh", "mediaSearchInput",
            "mediaSortSelect", "mediaLibraryGrid", "mediaLoadMore",
        ):
            with self.subTest(element_id=element_id):
                self.assertIn(f'id="{element_id}"', self.html)

    def test_browser_uses_backend_proxy_not_direct_storage_urls(self):
        self.assertIn('"/api/media/upload"', self.js)
        self.assertNotIn("?project_id=", self.js)
        self.assertNotIn("const selectedProject", self.js)
        self.assertNotIn("mediaProjectSelect", self.html)
        self.assertNotIn("mediaProjectFilter", self.html)
        self.assertIn('"/api/media?limit="', self.js)
        self.assertIn('"/api/media/" + encodeURIComponent(item.id) + "/download"', self.js)
        self.assertNotIn("/storage/v1/object/", self.js)
        self.assertNotIn("createSignedUrl", self.js)

    def test_account_switch_invalidates_old_media_requests_and_previews(self):
        self.assertIn("window.PWAStudioResetMediaLibrary", self.js)
        self.assertIn("mediaListAbortController?.abort()", self.js)
        self.assertIn("requestId !== mediaListRequestId", self.js)
        self.assertIn("URL.revokeObjectURL", self.js)

    def test_mini_cinema_persists_asset_references_for_drafts_and_completed_stages(self):
        self.assertEqual(self.js.count("current.mediaAssignments={...(current.mediaAssignments||{}),[stage.key]:assigned()}"), 2)
        self.assertEqual(self.js.count("current.mediaAssetSnapshots={...(current.mediaAssetSnapshots||{}),...(project.mediaAssetSnapshots||{})}"), 2)
        self.assertIn("Attach existing private library assets to this stage by ID", self.js)


if __name__ == "__main__":
    unittest.main()
