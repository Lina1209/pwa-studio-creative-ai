"""Conservative magic-byte checks for media upload staging.

Only a bounded prefix is inspected. This is format validation, not a decoder,
malware scanner, or content moderation system.
"""

def validate_media_signature(content_type: str, prefix: bytes) -> bool:
    """Return whether a bounded prefix matches the declared media container."""
    if not isinstance(content_type, str) or not isinstance(prefix, bytes):
        return False
    if len(prefix) < 12 or len(prefix) > 65536:
        return False

    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type == "image/jpeg":
        return prefix.startswith(b"\xff\xd8\xff")
    if media_type == "image/png":
        return prefix.startswith(b"\x89PNG\r\n\x1a\n")
    if media_type == "image/gif":
        return prefix.startswith((b"GIF87a", b"GIF89a"))
    if media_type == "image/webp":
        return prefix[:4] == b"RIFF" and prefix[8:12] == b"WEBP"
    if media_type == "audio/mpeg":
        return prefix.startswith(b"ID3") or (prefix[0] == 0xFF and (prefix[1] & 0xE0) == 0xE0)
    if media_type == "audio/wav":
        return prefix[:4] == b"RIFF" and prefix[8:12] == b"WAVE"
    if media_type == "audio/ogg":
        return prefix.startswith(b"OggS")
    if media_type in {"audio/webm", "video/webm"}:
        return prefix.startswith(b"\x1a\x45\xdf\xa3")
    if media_type in {"audio/mp4", "video/mp4", "video/quicktime"}:
        if prefix[4:8] != b"ftyp":
            return False
        brand = prefix[8:12]
        if media_type == "video/quicktime":
            return brand == b"qt  "
        if media_type == "video/mp4":
            return brand != b"qt  " and brand not in {b"M4A ", b"M4B "}
        return brand in {b"M4A ", b"M4B ", b"isom", b"mp42"}
    return False
