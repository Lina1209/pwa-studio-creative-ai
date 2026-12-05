import unittest
from unittest.mock import Mock

from app.core.config import Settings
from app.workers.audio_cleanup import run_once


class AudioCleanupWorkerEntrypointTests(unittest.TestCase):
    def test_disabled_by_default_does_not_load_settings_or_run_worker(self):
        settings_loader = Mock()
        reconciler = Mock()

        result = run_once(
            environ={},
            settings_loader=settings_loader,
            reconciler=reconciler,
        )

        self.assertEqual(result, 0)
        settings_loader.assert_not_called()
        reconciler.assert_not_called()

    def test_enabled_worker_runs_exactly_one_bounded_batch(self):
        settings = Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-only",
        )
        settings_loader = Mock(return_value=settings)
        reconciler = Mock(return_value={
            "scanned": 2,
            "completed": 1,
            "pending": 1,
            "alert_codes": [],
        })

        result = run_once(
            environ={
                "AUDIO_CLEANUP_WORKER_ENABLED": "true",
                "AUDIO_CLEANUP_BATCH_SIZE": "7",
            },
            settings_loader=settings_loader,
            reconciler=reconciler,
        )

        self.assertEqual(result, 0)
        settings_loader.assert_called_once_with()
        kwargs = reconciler.call_args.kwargs
        self.assertEqual(kwargs["batch_size"], 7)
        self.assertTrue(callable(kwargs["rest_call"]))
        self.assertTrue(callable(kwargs["storage_client_factory"]))
        self.assertTrue(callable(kwargs["headers_factory"]))

    def test_missing_storage_configuration_fails_closed(self):
        settings_loader = Mock(return_value=Settings())
        reconciler = Mock()

        result = run_once(
            environ={"AUDIO_CLEANUP_WORKER_ENABLED": "true"},
            settings_loader=settings_loader,
            reconciler=reconciler,
        )

        self.assertEqual(result, 2)
        reconciler.assert_not_called()

    def test_invalid_batch_size_fails_without_running_reconciler(self):
        settings_loader = Mock(return_value=Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-only",
        ))
        reconciler = Mock()

        result = run_once(
            environ={
                "AUDIO_CLEANUP_WORKER_ENABLED": "true",
                "AUDIO_CLEANUP_BATCH_SIZE": "1000",
            },
            settings_loader=settings_loader,
            reconciler=reconciler,
        )

        self.assertEqual(result, 1)
        reconciler.assert_not_called()

    def test_reconciler_failure_returns_nonzero(self):
        settings_loader = Mock(return_value=Settings(
            supabase_url="https://example.supabase.co",
            supabase_service_role_key="test-only",
        ))
        reconciler = Mock(side_effect=RuntimeError("sensitive url must not be logged"))

        result = run_once(
            environ={"AUDIO_CLEANUP_WORKER_ENABLED": "true"},
            settings_loader=settings_loader,
            reconciler=reconciler,
        )

        self.assertEqual(result, 1)


if __name__ == "__main__":
    unittest.main()
