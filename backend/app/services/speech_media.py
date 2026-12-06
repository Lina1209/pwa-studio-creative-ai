import asyncio
import json
import math


class MediaValidationError(Exception):
    """Audio media could not be safely inspected."""


async def validate_audio_duration(audio: bytes, *, max_seconds: int) -> float:
    """Inspect actual media metadata through FFprobe stdin without writing audio to disk."""
    if not audio or max_seconds < 1:
        raise MediaValidationError("Invalid audio input.")

    try:
        process = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v", "error",
            "-select_streams", "a:0",
            "-show_entries", "format=duration:stream=codec_type",
            "-of", "json",
            "-i", "pipe:0",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except (FileNotFoundError, OSError) as exc:
        raise MediaValidationError("Media probe is unavailable.") from exc

    try:
        stdout, _ = await asyncio.wait_for(process.communicate(input=audio), timeout=5.0)
    except asyncio.TimeoutError as exc:
        process.kill()
        await process.wait()
        raise MediaValidationError("Media probe timed out.") from exc

    if process.returncode != 0:
        raise MediaValidationError("Media probe rejected the input.")

    try:
        metadata = json.loads(stdout.decode("utf-8"))
        streams = metadata["streams"]
        duration = float(metadata["format"]["duration"])
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise MediaValidationError("Media duration is missing or invalid.") from exc

    if not streams or streams[0].get("codec_type") != "audio":
        raise MediaValidationError("No audio stream found.")
    if not math.isfinite(duration) or duration <= 0 or duration > max_seconds:
        raise MediaValidationError("Media duration is outside the allowed range.")
    return duration
