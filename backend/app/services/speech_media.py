import asyncio
import json
import math


class MediaValidationError(Exception):
    """Audio media could not be safely inspected."""


def _duration_from_packets(packets: list[dict]) -> float:
    starts = []
    ends = []
    for packet in packets:
        try:
            start = float(packet["pts_time"])
        except (KeyError, TypeError, ValueError):
            continue
        if not math.isfinite(start):
            continue
        starts.append(start)
        try:
            packet_duration = float(packet.get("duration_time", 0))
        except (TypeError, ValueError):
            packet_duration = 0
        if math.isfinite(packet_duration) and packet_duration > 0:
            ends.append(start + packet_duration)
        else:
            ends.append(start)
    if not starts:
        raise MediaValidationError("Packet timestamps are missing.")
    duration = max(ends) - min(starts)
    if not math.isfinite(duration) or duration <= 0:
        raise MediaValidationError("Packet duration is missing or invalid.")
    return duration


async def validate_audio_duration(audio: bytes, *, max_seconds: int) -> float:
    """Inspect actual media metadata through FFprobe stdin without writing audio to disk."""
    if not audio or max_seconds < 1:
        raise MediaValidationError("Invalid audio input.")

    try:
        process = await asyncio.create_subprocess_exec(
            "ffprobe",
            "-v", "error",
            "-select_streams", "a:0",
            "-show_packets",
            "-show_entries", "format=duration:stream=codec_type:packet=pts_time,duration_time",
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
    except (UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError) as exc:
        raise MediaValidationError("Media metadata is missing or invalid.") from exc

    if not streams or streams[0].get("codec_type") != "audio":
        raise MediaValidationError("No audio stream found.")

    # Some browser-recorded WebM files omit container-level duration metadata.
    # In that case, derive duration from the actual audio packet timestamps.
    duration = None
    try:
        duration = float(metadata.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        pass
    if duration is None or not math.isfinite(duration) or duration <= 0:
        duration = _duration_from_packets(metadata.get("packets", []))

    if not math.isfinite(duration) or duration <= 0 or duration > max_seconds:
        raise MediaValidationError("Media duration is outside the allowed range.")
    return duration
