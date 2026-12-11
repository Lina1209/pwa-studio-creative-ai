                preview_media(self._settings(), str(OWNER),
                              "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", "bytes=bad")
        self.assertEqual(caught.exception.status_code, 416)
        self.assertEqual(client_factory.call_count, 1)


    def test_rejects_noncanonical_storage_path_segments(self):
        from app.services.media_preview_service import _safe_path

        invalid_paths = (
            f"{OWNER}/uploads/./clip.mp4",
            f"{OWNER}/uploads//clip.mp4",
            f"{OWNER}/uploads/clip.mp4/",
            f"{OWNER}/uploads/../private/clip.mp4",
        )
        for path in invalid_paths:
            with self.subTest(path=path), self.assertRaises(HTTPException):
                _safe_path(path, OWNER)


if __name__ == "__main__":
    unittest.main()