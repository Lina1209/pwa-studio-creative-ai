"""Conservative magic-byte checks for media upload staging.

Only a bounded prefix is inspected. This is format validation, not a decoder,
malware scanner, or content moderation system.
"""

from app.services.media_upload_policy import validate_media_signature


def test_accepts_supported_image_signatures():
    assert validate_media_signature("image/jpeg", b"\xff\xd8\xff\xe0" + b"0" * 8)
    assert validate_media_signature("image/png", b"\x89PNG\r\n\x1a\n" + b"0" * 8)
    assert validate_media_signature("image/gif", b"GIF89a" + b"0" * 8)
    assert validate_media_signature("image/webp", b"RIFF" + b"0" * 4 + b"WEBP" + b"0" * 4)


def test_accepts_supported_audio_signatures():
    assert validate_media_signature("audio/mpeg", b"ID3" + b"0" * 9)
    assert validate_media_signature("audio/mpeg", b"\xff\xfb" + b"0" * 10)
    assert validate_media_signature("audio/wav", b"RIFF" + b"0" * 4 + b"WAVE" + b"0" * 4)
    assert validate_media_signature("audio/ogg", b"OggS" + b"0" * 8)
    assert validate_media_signature("audio/webm", b"\x1a\x45\xdf\xa3" + b"0" * 8)
    assert validate_media_signature("audio/mp4", b"\x00\x00\x00\x18ftypM4A " + b"0" * 8)


def test_accepts_supported_video_signatures():
    assert validate_media_signature("video/mp4", b"\x00\x00\x00\x18ftypisom" + b"0" * 8)
    assert validate_media_signature("video/webm", b"\x1a\x45\xdf\xa3" + b"0" * 8)
    assert validate_media_signature("video/quicktime", b"\x00\x00\x00\x18ftypqt  " + b"0" * 8)


def test_rejects_mismatched_or_unknown_signatures():
    assert not validate_media_signature("image/png", b"<html><body>nope</body></html>")
    assert not validate_media_signature("image/jpeg", b"\x89PNG\r\n\x1a\n" + b"0" * 8)
    assert not validate_media_signature("video/mp4", b"\x00\x00\x00\x18ftypqt  " + b"0" * 8)
    assert not validate_media_signature("video/quicktime", b"\x00\x00\x00\x18ftypisom" + b"0" * 8)
    assert not validate_media_signature("application/pdf", b"%PDF-1.7" + b"0" * 8)


def test_rejects_short_or_non_bytes_prefixes():
    assert not validate_media_signature("image/png", b"\x89PNG")
    assert not validate_media_signature("image/png", "not bytes")
    assert not validate_media_signature("image/png", None)
