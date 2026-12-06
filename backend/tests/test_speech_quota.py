import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from redis.exceptions import ConnectionError as RedisConnectionError

from app.services.speech_quota import (
    SpeechQuotaDuplicate,
    SpeechQuotaExceeded,
    SpeechQuotaUnavailable,
    reserve_stt_request,
    release_stt_request,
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
        self.assertTrue(args[0].startswith("pwa:{stt}:user:"))
        self.assertIn("redis.call('INCR', KEYS[1])", script)
        self.assertIn("redis.call('INCR', KEYS[2])", script)
        self.assertEqual(args[4], 3)
        self.assertEqual(args[5], 25)


    async def test_custom_diagnostic_namespace_is_isolated(self):
        fake = FakeRedis(result=0)
        prefix = "pwa:{stt-selftest:unique-run}"
        with patch("app.services.speech_quota._get_client", return_value=fake):
            await reserve_stt_request(
                self.settings(),
                "123e4567-e89b-12d3-a456-426614174000",
                "123e4567-e89b-12d3-a456-426614174001",
                key_prefix=prefix,
            )
        keys = fake.calls[0][2][:4]
        self.assertTrue(all(key.startswith(prefix + ":") for key in keys))
        self.assertFalse(any(key.startswith("pwa:{stt}:") for key in keys))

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

    async def test_duplicate_check_precedes_active_lock_check(self):
        from app.services.speech_quota import _RESERVE_SCRIPT

        self.assertLess(
            _RESERVE_SCRIPT.index("KEYS[4]"),
            _RESERVE_SCRIPT.index("KEYS[3]"),
        )

    async def test_release_uses_compare_and_delete_script(self):
        fake = FakeRedis(result=1)
        with patch("app.services.speech_quota._get_client", return_value=fake):
            await release_stt_request(
                self.settings(),
                "123e4567-e89b-12d3-a456-426614174000",
                "123e4567-e89b-12d3-a456-426614174001",
            )
        self.assertEqual(len(fake.calls), 1)
        script, numkeys, args = fake.calls[0]
        self.assertEqual(numkeys, 1)
        self.assertIn("redis.call('GET', KEYS[1]) == ARGV[1]", script)
        self.assertIn("redis.call('DEL', KEYS[1])", script)
        self.assertEqual(args[1], "123e4567-e89b-12d3-a456-426614174001")

    async def test_release_redis_error_is_non_fatal_and_lease_expires(self):
        fake = FakeRedis(error=RedisConnectionError("private connection detail"))
        with patch("app.services.speech_quota._get_client", return_value=fake):
            await release_stt_request(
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


@unittest.skipUnless(__import__("os").environ.get("STT_TEST_REDIS_URL"), "requires ephemeral Redis service")
class SpeechQuotaRedisIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        import os
        from uuid import uuid4
        from redis.asyncio import Redis
        import app.services.speech_quota as quota

        self.user_id = str(uuid4())
        self.redis_url = os.environ["STT_TEST_REDIS_URL"]
        self.redis = Redis.from_url(self.redis_url, decode_responses=True)
        await self.redis.flushdb()  # CI provides a dedicated ephemeral Redis DB.
        quota._client = self.redis
        quota._client_url = self.redis_url
        self.settings = type("Settings", (), {
            "redis_url": self.redis_url,
            "stt_user_window_seconds": 600,
            "stt_user_window_limit": 3,
            "stt_global_daily_limit": 25,
            "stt_concurrency_lease_ms": 60000,
        })()

    async def asyncTearDown(self):
        await self.redis.flushdb()
        await self.redis.aclose()

    async def test_concurrent_requests_are_atomically_serialized_and_quota_enforced(self):
        from uuid import uuid4
        from app.services.speech_quota import (
            SpeechQuotaDuplicate,
            SpeechQuotaExceeded,
            release_stt_request,
            reserve_stt_request,
        )

        request_ids = [str(uuid4()) for _ in range(8)]

        async def attempt(request_id):
            try:
                token = await reserve_stt_request(self.settings, self.user_id, request_id)
                return ("ok", token)
            except SpeechQuotaExceeded:
                return ("limited", None)

        results = await asyncio.gather(*(attempt(rid) for rid in request_ids))
        accepted = [token for state, token in results if state == "ok"]
        limited = [state for state, _ in results if state == "limited"]
        self.assertEqual(len(accepted), 1)
        self.assertEqual(len(limited), 7)

        await release_stt_request(self.settings, self.user_id, accepted[0])

        # The first accepted request consumed one quota unit. Two more fit; the fourth does not.
        second = await reserve_stt_request(self.settings, self.user_id, str(uuid4()))
        await release_stt_request(self.settings, self.user_id, second)
        third = await reserve_stt_request(self.settings, self.user_id, str(uuid4()))
        await release_stt_request(self.settings, self.user_id, third)
        with self.assertRaises(SpeechQuotaExceeded):
            await reserve_stt_request(self.settings, self.user_id, str(uuid4()))

    async def test_global_daily_ceiling_applies_across_users(self):
        from uuid import uuid4
        from app.services.speech_quota import SpeechQuotaExceeded, release_stt_request, reserve_stt_request

        self.settings.stt_global_daily_limit = 2
        for _ in range(2):
            user_id = str(uuid4())
            token = await reserve_stt_request(self.settings, user_id, str(uuid4()))
            await release_stt_request(self.settings, user_id, token)
        with self.assertRaises(SpeechQuotaExceeded):
            await reserve_stt_request(self.settings, str(uuid4()), str(uuid4()))

    async def test_idempotency_key_is_atomic_and_duplicate_is_rejected(self):
        from uuid import uuid4
        from app.services.speech_quota import (
            SpeechQuotaDuplicate,
            release_stt_request,
            reserve_stt_request,
        )

        request_id = str(uuid4())
        token = await reserve_stt_request(self.settings, self.user_id, request_id)
        await release_stt_request(self.settings, self.user_id, token)
        with self.assertRaises(SpeechQuotaDuplicate):
            await reserve_stt_request(self.settings, self.user_id, request_id)
