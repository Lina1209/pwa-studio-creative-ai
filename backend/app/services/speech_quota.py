import asyncio
import logging
from datetime import datetime, timezone

from redis.asyncio import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)

_client: Redis | None = None
_client_url: str | None = None

_RESERVE_SCRIPT = """
if redis.call('EXISTS', KEYS[4]) == 1 then
  return 4
end
if redis.call('EXISTS', KEYS[3]) == 1 then
  return 3
end
local user_count = tonumber(redis.call('GET', KEYS[1]) or '0')
local global_count = tonumber(redis.call('GET', KEYS[2]) or '0')
if user_count >= tonumber(ARGV[1]) then
  return 1
end
if global_count >= tonumber(ARGV[2]) then
  return 2
end
redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], tonumber(ARGV[3]))
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[4]))
redis.call('SET', KEYS[3], ARGV[5], 'PX', tonumber(ARGV[6]))
redis.call('SET', KEYS[4], 'reserved', 'EX', tonumber(ARGV[7]))
return 0
"""

_RELEASE_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
"""


class SpeechQuotaError(Exception):
    """Base class for shared STT quota reservation failures."""


class SpeechQuotaUnavailable(SpeechQuotaError):
    """Shared quota storage is missing or unavailable."""

    def __init__(self, message: str, diagnostic_stage: str | None = None):
        super().__init__(message)
        self.diagnostic_stage = diagnostic_stage


class SpeechQuotaExceeded(SpeechQuotaError):
    """A shared quota or concurrency limit was reached."""


class SpeechQuotaDuplicate(SpeechQuotaError):
    """This user has already reserved the supplied idempotency key."""


def _get_client(redis_url: str) -> Redis:
    global _client, _client_url
    if _client is None or _client_url != redis_url:
        _client = Redis.from_url(
            redis_url,
            decode_responses=True,
            socket_connect_timeout=1.0,
            socket_timeout=1.0,
            health_check_interval=30,
        )
        _client_url = redis_url
    return _client


async def reserve_stt_request(
    settings, user_id: str, request_id: str, *, key_prefix: str = "pwa:{stt}"
) -> str:
    """Atomically reserve shared user/global quota and a per-user concurrency lease."""
    redis_url = settings.redis_url
    if not redis_url:
        raise SpeechQuotaUnavailable("Shared STT quota storage is not configured.")

    now = datetime.now(timezone.utc)
    window = int(now.timestamp()) // settings.stt_user_window_seconds
    day = now.strftime("%Y%m%d")
    lock_token = request_id
    prefix = "pwa:{stt}"
    keys = [
        f"{prefix}:user:{user_id}:window:{window}",
        f"{prefix}:global:day:{day}",
        f"{prefix}:user:{user_id}:lock",
        f"{prefix}:user:{user_id}:request:{request_id}",
    ]

    try:
        result = await _get_client(redis_url).eval(
            _RESERVE_SCRIPT,
            4,
            *keys,
            settings.stt_user_window_limit,
            settings.stt_global_daily_limit,
            settings.stt_user_window_seconds + 5,
            172800,
            lock_token,
            settings.stt_concurrency_lease_ms,
            86400,
        )
    except (RedisError, asyncio.TimeoutError, OSError, ValueError) as exc:
        raise SpeechQuotaUnavailable("Shared STT quota storage is unavailable.") from exc

    if result == 1 or result == 2 or result == 3:
        raise SpeechQuotaExceeded("Shared STT request limit reached.")
    if result == 4:
        raise SpeechQuotaDuplicate("This STT request was already reserved.")
    if result != 0:
        raise SpeechQuotaUnavailable("Shared STT quota reservation failed.")
    return lock_token


async def release_stt_request(
    settings, user_id: str, lock_token: str, *, key_prefix: str = "pwa:{stt}"
) -> None:
    """Release only the concurrency lease; quota reservations are never refunded."""
    if not settings.redis_url:
        return
    key = f"{key_prefix}:user:{user_id}:lock"
    try:
        await _get_client(settings.redis_url).eval(_RELEASE_SCRIPT, 1, key, lock_token)
    except (RedisError, asyncio.TimeoutError, OSError, ValueError):
        # The lease has a short TTL; do not expose Redis details or mask provider results.
        logger.warning("STT concurrency lease release failed; lease will expire by TTL.")


async def check_stt_quota_storage(settings) -> None:
    """Verify Redis connectivity without reserving quota or calling an STT provider."""
    if not settings.redis_url:
        raise SpeechQuotaUnavailable("Shared STT quota storage is not configured.")
    try:
        client = _get_client(settings.redis_url)
    except ValueError as exc:
        raise SpeechQuotaUnavailable("Shared STT quota client configuration is invalid.", diagnostic_stage="client_creation") from exc

    try:
        await client.ping()
    except (RedisError, asyncio.TimeoutError, OSError, ValueError) as exc:
        raise SpeechQuotaUnavailable("Shared STT quota storage is unavailable.", diagnostic_stage="ping") from exc
