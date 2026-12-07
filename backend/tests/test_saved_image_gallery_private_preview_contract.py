from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class SavedImagePrivatePreviewContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frontend = (ROOT / "app.js").read_text(encoding="utf-8")
        cls.image_service = (ROOT / "backend" / "app" / "services" / "image_service.py").read_text(encoding="utf-8")

    def test_saved_gallery_uses_authenticated_asset_id_preview(self):
        self.assertIn("const getSavedImagePreview = asset =>", self.frontend)
        self.assertIn("fetchPrivateMediaPreview(assetId)", self.frontend)
        self.assertIn("getSavedImagePreview(asset).then(url =>", self.frontend)
        self.assertNotIn("img.src = asset.image_url", self.frontend)
        self.assertNotIn("link.href = asset.image_url", self.frontend)

    def test_generation_result_preview_uses_asset_id_not_signed_url(self):
        self.assertIn("fetchPrivateMediaPreview(result.asset_id)", self.frontend)
        self.assertNotIn("preview.src = result.image_url", self.frontend)
        self.assertNotIn("download.href = result.image_url", self.frontend)
        self.assertNotIn('"image_url": image_url', self.image_service)
        self.assertNotIn("/storage/v1/object/sign/", self.image_service)

    def test_character_reference_handoff_has_the_asset_id_alias(self):
        self.assertIn('"id": row["id"], "asset_id": row["id"]', self.image_service)
        self.assertIn("fetchPrivateMediaPreview(asset.asset_id)", self.frontend)

    def test_no_frontend_consumer_calls_the_legacy_signed_url_route(self):
        self.assertNotIn('"/api/media/assets/" + encodeURIComponent(assetId) + "/url"', self.frontend)
        self.assertNotIn('"/url"', self.frontend)


if __name__ == "__main__":
    unittest.main()
