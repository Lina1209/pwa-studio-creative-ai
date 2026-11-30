import unittest

from app.services.media_asset_compat import legacy_media_asset_fields


class MediaAssetCompatibilityTests(unittest.TestCase):
    def test_maps_server_generated_private_path_to_legacy_columns(self):
        fields = legacy_media_asset_fields(
            "00000000-0000-0000-0000-000000000001/images/generated.webp",
            "image/webp",
        )
        self.assertEqual(fields, {
            "file_name": "generated.webp",
            "file_type": "image/webp",
            "storage_path": "00000000-0000-0000-0000-000000000001/images/generated.webp",
        })

    def test_rejects_absolute_paths(self):
        with self.assertRaises(ValueError):
            legacy_media_asset_fields(
                "/storage/v1/object/studio-media/private/file.png",
                "image/png",
            )

    def test_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            legacy_media_asset_fields(
                "owner/images/../../other/file.png",
                "image/png",
            )

    def test_rejects_missing_mime_type(self):
        with self.assertRaises(ValueError):
            legacy_media_asset_fields("owner/images/file.png", "")


if __name__ == "__main__":
    unittest.main()
