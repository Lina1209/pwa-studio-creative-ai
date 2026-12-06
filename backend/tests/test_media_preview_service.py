import unittest
from uuid import UUID

from fastapi import HTTPException

from app.services.media_preview_service import (
    MAX_PREVIEW_BYTES,
    _parse_range,
    _safe_path,
)

OWNER = UUID("11111111-1111-4111-8111-111111111111")


class PrivateMediaPreviewValidationTests(unittest.TestCase):
    def test_accepts_open_and_closed_ranges(self):
        self.assertEqual(_parse_range("bytes=0-99"), (0, 99))
        self.assertEqual(_parse_range("bytes=100-"), (100, MAX_PREVIEW_BYTES - 1))
        self.assertIsNone(_parse_range(None))

    def test_rejects_invalid_and_oversized_ranges(self):
        for value in ("items=0-1", "bytes=-20", "bytes=20-10", f"bytes=0-{MAX_PREVIEW_BYTES}"):
            with self.subTest(value=value), self.assertRaises(HTTPException) as caught:
                _parse_range(value)
            self.assertEqual(caught.exception.status_code, 416)

    def test_storage_path_is_confined_to_authenticated_owner(self):
        self.assertEqual(
            _safe_path(f"{OWNER}/uploads/private.mp4", OWNER),
            f"{OWNER}/uploads/private.mp4",
        )
        for value in (
            "22222222-2222-4222-8222-222222222222/uploads/private.mp4",
            f"{OWNER}/../other/private.mp4",
            f"/{OWNER}/uploads/private.mp4",
            f"{OWNER}\\\\uploads\\\\private.mp4",
        ):
            with self.subTest(value=value), self.assertRaises(HTTPException) as caught:
                _safe_path(value, OWNER)
            self.assertEqual(caught.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
