import unittest
from uuid import UUID

from app.services.media_upload_policy import (
    ALLOWED_MEDIA_TYPES,
    MAX_MEDIA_UPLOAD_BYTES,
    validate_media_upload,
)


USER_ID = "00000000-0000-0000-0000-000000000001"


class MediaUploadPolicyTests(unittest.TestCase):
    def test_all_allowlisted_media_types_have_extensions(self):
        self.assertTrue(ALLOWED_MEDIA_TYPES)
        self.assertTrue(all(extensions for extensions in ALLOWED_MEDIA_TYPES.values()))

    def test_generates_server_owned_user_scoped_path(self):
        result = validate_media_upload(
            user_id=USER_ID,
            filename="../../private/my-film.mp4",
            content_type="video/mp4",
            size_bytes=1024,
        )
        self.assertTrue(result.storage_path.startswith(f"{USER_ID}/"))
        self.assertNotIn("private", result.storage_path)
        self.assertNotIn("my-film", result.storage_path)
        self.assertTrue(result.storage_path.endswith(".mp4"))
        UUID(result.storage_path.split("/")[1].split(".")[0])

    def test_rejects_invalid_user_id(self):
        with self.assertRaises(ValueError):
            validate_media_upload(
                user_id="../other-user",
                filename="image.png",
                content_type="image/png",
                size_bytes=10,
            )

    def test_rejects_extension_content_type_mismatch(self):
        with self.assertRaises(ValueError):
            validate_media_upload(
                user_id=USER_ID,
                filename="image.png",
                content_type="image/jpeg",
                size_bytes=10,
            )

    def test_rejects_svg_and_unknown_types(self):
        for filename, content_type in [
            ("vector.svg", "image/svg+xml"),
            ("payload.html", "text/html"),
            ("script.js", "application/javascript"),
        ]:
            with self.subTest(filename=filename):
                with self.assertRaises(ValueError):
                    validate_media_upload(
                        user_id=USER_ID,
                        filename=filename,
                        content_type=content_type,
                        size_bytes=10,
                    )

    def test_rejects_zero_negative_and_boolean_sizes(self):
        for size in (0, -1, True):
            with self.subTest(size=size):
                with self.assertRaises(ValueError):
                    validate_media_upload(
                        user_id=USER_ID,
                        filename="clip.mp4",
                        content_type="video/mp4",
                        size_bytes=size,
                    )

    def test_rejects_files_over_bucket_limit(self):
        with self.assertRaises(ValueError):
            validate_media_upload(
                user_id=USER_ID,
                filename="clip.mp4",
                content_type="video/mp4",
                size_bytes=MAX_MEDIA_UPLOAD_BYTES + 1,
            )

    def test_accepts_exact_bucket_limit(self):
        result = validate_media_upload(
            user_id=USER_ID,
            filename="clip.mp4",
            content_type="video/mp4",
            size_bytes=MAX_MEDIA_UPLOAD_BYTES,
        )
        self.assertEqual(result.size_bytes, MAX_MEDIA_UPLOAD_BYTES)


if __name__ == "__main__":
    unittest.main()
