import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from redis.exceptions import ConnectionError as RedisConnectionError

from app.services.speech_quota import (
    SpeechQuotaDuplicate,
    SpeechQuotaExceeded,
    SpeechQuotaUnavailable,
    reserve_stt_request,
)


class FakeRedis:
    def __init__(self, result=0, error=None):
        self.result = result
        self.error = error
        self.calls = []

    async def eval(self, script, numkeys, *args):
        self.calls.append((script, numkeys, args))
        if self.error:
            raise self.error
        return self.result


class SpeechQuotaTests(unittest.IsolatedAsyncioTestCase):
    def settings(self, **overrides):
        values = {
            "redis_url": "rediss://private-test",
            "stt_user_window_seconds": 600,
            "stt_user_window_limit": 3,
            "stt_global_daily_limit": 25,
            "stt_concurrency_lease_ms": 60000,
        }
        values.update(overrides)
        return type("Settings", (), values)()

    async def test_missing_redis_url_fails_closed(self):
        with self.assertRaises(SpeechQuotaUnavailable):
            await reserve_stt_request(
                self.settings(redis_url=None),
                "123e4567-e89b-12d3-a456-426614174000",
                "123e4567-e89b-12d3-a456-426614174001",
            )

    async def test_redis_connection_failure_fails_closed(self):
        fake = FakeRedis(error=RedisConnectionError("private connection detail"))
        with patch("app.services.speech_quota._get_client", return_value=fake):
            with self.assertRaises(SpeechQuotaUnavailable):
                await reserve_stt_request(
                    self.settings(),
                    "123e4567-e89b-12d3-a456-426614174000",
                    "123e4567-e89b-12d3-a456-426614174001",
                )

    async def test_success_uses_one_atomic_lua_reservation(self):
        fake = FakeRedis(result=0)
        with patch("app.services.speech_quota._get_client", return_value=fake):
            token = await reserve_stt_request(
                self.settings(),
                "123e4567-e89b-12d3-a456-426614174000",
                "123e4567-e89b-12d3-a456-426614174001",
            )
        self.assertEqual(token, "123e4567-e89b-12d3-a456-426614174001")
        self.assertEqual(len(fake.calls), 1)
        script, numkeys, args = fake.calls[0]
        self.assertEqual(numkeys, 4)
        self.assertIn("redis.call('INCR', KEYS[1])", script)
        self.assertIn("redis.call('INCR', KEYS[2])", script)
        self.assertEqual(args[4], 3)
        self.assertEqual(args[5], 25)

    async def test_user_global_and_concurrency_limits_reject(self):
        for result in (1, 2, 3):
            fake = FakeRedis(result=result)
            with patch("app.services.speech_quota._get_client", return_value=fake):
                with self.assertRaises(SpeechQuotaExceeded):
                    await reserve_stt_request(
                        self.settings(),
                        "123e4567-e89b-12d3-a456-426614174000",
                        "123e4567-e89b-12d3-a456-426614174001",
                    )

    async def test_duplicate_idempotency_key_is_rejected(self):
        fake = FakeRedis(result=4)
        with patch("app.services.speech_quota._get_client", return_value=fake):
            with self.assertRaises(SpeechQuotaDuplicate):
                await reserve_stt_request(
                    self.settings(),
                    "123e4567-e89b-12d3-a456-426614174000",
                    "123e4567-e89b-12d3-a456-426614174001",
                )


if __name__ == "__main__":
    unittest.main()
