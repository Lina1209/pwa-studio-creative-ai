import unittest

from app.services.media_asset_adapter import (
    canonical_media_asset_payload, validate_owned_image_reference,
)

OWNER = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-000000000002"


class CanonicalMediaAssetAdapterTests(unittest.TestCase):
    def test_emits_canonical_columns_and_keeps_legacy_metadata(self):
        payload = canonical_media_asset_payload(
            owner_id=OWNER, asset_id=OTHER, file_name="clip.mp4",
            file_type="video/mp4", storage_path=f"{OWNER}/videos/clip.mp4",
            metadata={"generation_job_id": "job-1", "kind": "video", "file_size_bytes": 42},
        )
        self.assertEqual(payload["id"], OTHER)
        self.assertEqual(payload["storage_path"], f"{OWNER}/videos/clip.mp4")
        self.assertEqual(payload["metadata"]["generation_job_id"], "job-1")
        for legacy_column in ("generation_job_id", "kind", "bucket_id", "object_path", "mime_type", "file_size_bytes"):
            self.assertNotIn(legacy_column, payload)

    def test_rejects_path_outside_owner_namespace(self):
        with self.assertRaises(ValueError):
            canonical_media_asset_payload(
                owner_id=OWNER, file_name="x.png", file_type="image/png",
                storage_path=f"{OTHER}/images/x.png",
            )

    def test_rejects_path_traversal(self):
        with self.assertRaises(ValueError):
            canonical_media_asset_payload(
                owner_id=OWNER, file_name="x.png", file_type="image/png",
                storage_path=f"{OWNER}/images/../x.png",
            )

    def test_validates_owned_image_reference(self):
        asset = {"owner_id": OWNER, "file_type": "image/webp",
                 "storage_path": f"{OWNER}/images/x.webp"}
        self.assertEqual(validate_owned_image_reference(asset, OWNER), asset["storage_path"])

    def test_rejects_foreign_or_non_image_reference(self):
        with self.assertRaises(PermissionError):
            validate_owned_image_reference(
                {"owner_id": OTHER, "file_type": "image/png",
                 "storage_path": f"{OTHER}/images/x.png"}, OWNER)
        with self.assertRaises(ValueError):
            validate_owned_image_reference(
                {"owner_id": OWNER, "file_type": "video/mp4",
                 "storage_path": f"{OWNER}/videos/x.mp4"}, OWNER)


    def test_accepts_gif_as_supported_image_reference(self):
        asset = {"owner_id": OWNER, "file_type": "image/gif",
                 "storage_path": f"{OWNER}/uploads/animated.gif"}
        self.assertEqual(validate_owned_image_reference(asset, OWNER), asset["storage_path"])


if __name__ == "__main__":
    unittest.main()
