import unittest
from app.services.media_asset_adapter import canonical_media_asset_payload, validate_owned_image_reference

OWNER = "00000000-0000-0000-0000-000000000001"
OTHER = "00000000-0000-0000-0000-000000000002"
PROJECT = "00000000-0000-0000-0000-000000000003"

class CanonicalMediaAssetAdapterTests(unittest.TestCase):
    def test_maps_to_canonical_columns_only(self):
        payload = canonical_media_asset_payload(
            owner_id=OWNER, project_id=PROJECT, file_name="portrait.png",
            file_type="image/png", storage_path=f"{OWNER}/images/portrait.png",
            metadata={"generation_job_id": "job-123", "source": "image-generator"})
        self.assertEqual(payload["file_name"], "portrait.png")
        self.assertEqual(payload["file_type"], "image/png")
        self.assertEqual(payload["storage_path"], f"{OWNER}/images/portrait.png")
        self.assertEqual(payload["metadata"]["generation_job_id"], "job-123")
        for legacy in ("kind", "bucket_id", "object_path", "generation_job_id"):
            self.assertNotIn(legacy, payload)

    def test_metadata_is_copied(self):
        source = {"nested": {"key": "value"}}
        payload = canonical_media_asset_payload(owner_id=OWNER, file_name="a.png",
            file_type="image/png", storage_path=f"{OWNER}/a.png", metadata=source)
        payload["metadata"]["nested"]["key"] = "changed"
        self.assertEqual(source["nested"]["key"], "value")

    def test_rejects_foreign_path_and_traversal(self):
        with self.assertRaises(ValueError):
            canonical_media_asset_payload(owner_id=OWNER, file_name="a.png",
                file_type="image/png", storage_path=f"{OTHER}/a.png")
        with self.assertRaises(ValueError):
            canonical_media_asset_payload(owner_id=OWNER, file_name="a.png",
                file_type="image/png", storage_path=f"{OWNER}/images/../x.png")

    def test_reference_requires_owner_and_image(self):
        asset = {"owner_id": OWNER, "file_type": "image/webp",
                 "storage_path": f"{OWNER}/references/ref.webp"}
        self.assertEqual(validate_owned_image_reference(asset, OWNER), asset["storage_path"])
        with self.assertRaises(PermissionError):
            validate_owned_image_reference(asset, OTHER)
        asset["file_type"] = "video/mp4"
        with self.assertRaises(ValueError):
            validate_owned_image_reference(asset, OWNER)

    def test_reference_rejects_foreign_storage_path(self):
        asset = {"owner_id": OWNER, "file_type": "image/png",
                 "storage_path": f"{OTHER}/references/ref.png"}
        with self.assertRaises(PermissionError):
            validate_owned_image_reference(asset, OWNER)

if __name__ == "__main__":
    unittest.main()
