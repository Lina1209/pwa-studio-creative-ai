import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from app.services.speech_media import MediaValidationError, validate_audio_duration


class FakeProcess:
    def __init__(self, payload, returncode=0):
        self.payload = payload
        self.returncode = returncode
        self.killed = False

    async def communicate(self, input=None):
        self.input = input
        return self.payload, b""

    def kill(self):
        self.killed = True

    async def wait(self):
        return self.returncode


class AudioDurationValidationTests(unittest.IsolatedAsyncioTestCase):
    async def test_accepts_verified_short_audio_duration(self):
        payload = json.dumps({
            "streams": [{"codec_type": "audio"}],
            "format": {"duration": "2.75"},
        }).encode()
        process = FakeProcess(payload)
        with patch("app.services.speech_media.asyncio.create_subprocess_exec", new=AsyncMock(return_value=process)):
            duration = await validate_audio_duration(b"webm-bytes", max_seconds=30)
        self.assertEqual(duration, 2.75)
        self.assertEqual(process.input, b"webm-bytes")

    async def test_uses_packet_timestamps_when_webm_container_duration_is_missing(self):
        payload = json.dumps({
            "streams": [{"codec_type": "audio"}],
            "format": {"duration": "N/A"},
            "packets": [
                {"pts_time": "0.000", "duration_time": "0.020"},
                {"pts_time": "0.020", "duration_time": "0.020"},
                {"pts_time": "2.960", "duration_time": "0.020"},
            ],
        }).encode()
        with patch("app.services.speech_media.asyncio.create_subprocess_exec", new=AsyncMock(return_value=FakeProcess(payload))):
            duration = await validate_audio_duration(b"browser-webm", max_seconds=30)
        self.assertAlmostEqual(duration, 2.98)

    async def test_rejects_duration_above_limit(self):
        payload = json.dumps({
            "streams": [{"codec_type": "audio"}],
            "format": {"duration": "31.0"},
        }).encode()
        with patch("app.services.speech_media.asyncio.create_subprocess_exec", new=AsyncMock(return_value=FakeProcess(payload))):
            with self.assertRaises(MediaValidationError):
                await validate_audio_duration(b"webm-bytes", max_seconds=30)

    async def test_rejects_missing_duration_or_audio_stream(self):
        payload = json.dumps({"streams": [], "format": {"duration": "2"}}).encode()
        with patch("app.services.speech_media.asyncio.create_subprocess_exec", new=AsyncMock(return_value=FakeProcess(payload))):
            with self.assertRaises(MediaValidationError):
                await validate_audio_duration(b"invalid", max_seconds=30)

    async def test_rejects_malformed_probe_output(self):
        with patch("app.services.speech_media.asyncio.create_subprocess_exec", new=AsyncMock(return_value=FakeProcess(b"not-json"))):
            with self.assertRaises(MediaValidationError):
                await validate_audio_duration(b"invalid", max_seconds=30)

    async def test_fails_closed_when_ffprobe_is_missing(self):
        with patch("app.services.speech_media.asyncio.create_subprocess_exec", new=AsyncMock(side_effect=FileNotFoundError)):
            with self.assertRaises(MediaValidationError):
                await validate_audio_duration(b"webm-bytes", max_seconds=30)


if __name__ == "__main__":
    unittest.main()
