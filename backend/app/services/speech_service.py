import httpx


class SpeechProviderError(Exception):
    """A provider failure without exposing upstream response bodies or credentials."""


class SpeechProviderRateLimitError(SpeechProviderError):
    """The provider rejected the request because of rate limiting."""


async def transcribe_with_deepgram(settings, audio: bytes, content_type: str) -> str:
    """Send one explicitly consented, short recording to Deepgram; never persist it."""
    if not settings.deepgram_api_key:
        raise SpeechProviderError("Speech provider is not configured.")

    params = {
        "model": "nova-3",
        "language": "ru",
        "smart_format": "true",
        # Explicitly opt this request out of Deepgram's Model Improvement Program.
        "mip_opt_out": "true",
    }
    headers = {
        "Authorization": f"Token {settings.deepgram_api_key}",
        "Content-Type": content_type,
    }

    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=5.0)
        ) as client:
            response = await client.post(
                "https://api.deepgram.com/v1/listen",
                params=params,
                headers=headers,
                content=audio,
            )
    except httpx.TimeoutException as exc:
        raise SpeechProviderError("Speech recognition provider timed out.") from exc
    except httpx.RequestError as exc:
        raise SpeechProviderError("Speech recognition provider is unavailable.") from exc

    if response.status_code == 429:
        raise SpeechProviderRateLimitError("Speech recognition provider rate limit reached.")
    if response.is_error:
        # Do not forward provider response bodies; they may contain operational details.
        raise SpeechProviderError("Speech recognition provider rejected the request.")

    try:
        payload = response.json()
        transcript = payload["results"]["channels"][0]["alternatives"][0]["transcript"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise SpeechProviderError("Speech recognition provider returned an invalid response.") from exc

    if not isinstance(transcript, str):
        raise SpeechProviderError("Speech recognition provider returned an invalid transcript.")
    return transcript.strip()
